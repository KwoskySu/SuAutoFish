//! Read-only desktop view of the last optimized pond session. No cleanup, account
//! migration or log publication. All paths are derived from the portable root.
use chrono::DateTime;
use serde_json::{json, Value};
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

fn time(v: &Value) -> Option<i64> {
    DateTime::parse_from_rfc3339(v.as_str()?)
        .ok()
        .map(|d| d.timestamp_millis())
}

fn regular(p: &Path, dir: bool) -> bool {
    let Ok(m) = p.symlink_metadata() else {
        return false;
    };
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    !m.is_symlink() && if dir { m.is_dir() } else { m.is_file() }
}

fn candidates(parent: &Path, suffix: &str) -> Vec<(SystemTime, PathBuf)> {
    if !regular(parent, true) {
        return vec![];
    }
    let mut files = Vec::new();
    let Ok(entries) = fs::read_dir(parent) else {
        return files;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().and_then(|v| v.to_str()) != Some(suffix) || !regular(&path, false) {
            continue;
        }
        let Some(stem) = path.file_stem().and_then(|s| s.to_str()) else {
            continue;
        };
        let digits =
            |s: &str| !s.is_empty() && s.len() <= 32 && s.bytes().all(|c| c.is_ascii_digit());
        let valid = match suffix {
            "json" => digits(stem),
            "log" => stem
                .split_once('-')
                .is_some_and(|(d, p)| d.len() == 8 && digits(d) && digits(p)),
            _ => false,
        };
        if !valid {
            continue;
        }
        if let Ok(t) = entry.metadata().and_then(|m| m.modified()) {
            files.push((t, path));
        }
    }
    files.sort_unstable_by_key(|x| std::cmp::Reverse(x.0));
    files
}

fn project(session: &Value, fallback: bool) -> Value {
    let mut out = json!({"fallback":fallback});
    for field in [
        "started_at",
        "updated_at",
        "ended_at",
        "status",
        "duration_secs",
        "casts",
        "catches",
        "gold_catches",
        "purple_catches",
        "radiant_catches",
        "eats",
        "escaped",
        "timeouts",
    ] {
        if let Some(val) = session
            .get(field)
            .filter(|v| v.is_number() || v.is_string())
        {
            out[field] = val.clone();
        }
    }
    for field in [
        "pond_build",
        "pond_cancels",
        "pond_diag_steps",
        "pond_restored",
        "pond_idle",
        "pond_turns",
        "pond_aim_s",
        "pond_landing_s",
        "pond_cancel_s",
        "pond_miss_s",
    ] {
        let v = &session["meta"][field];
        if v.is_number()
            || (field == "pond_build"
                && v.as_str()
                    .is_some_and(|s| s.starts_with("塘线 ") && s.len() <= 28))
        {
            out[field] = v.clone();
        }
    }
    // Send only the backend category. Never project arbitrary session metadata.
    if let Some(s) = session["meta"]["pond_backend"].as_str() {
        let device = if s.matches("dml:").count() == 2 {
            "directml"
        } else if s.matches("cpu").count() + s.matches("opencv_dnn").count() == 2 {
            "cpu"
        } else {
            "mixed"
        };
        out["pond_device"] = json!(device);
    }
    let mut fish: Vec<_> = session["fish"]
        .as_object()
        .into_iter()
        .flat_map(|m| m.iter())
        .filter_map(|(k, v)| Some((k, v.as_u64()?)))
        .filter(|(k, n)| *n > 0 && k.chars().count() <= 32)
        .collect();
    fish.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(b.0)));
    out["fish"] = json!(fish.iter().take(64).collect::<Vec<_>>());
    if let Some(last) = session["last_catch"]["name"].as_str() {
        out["last_fish"] = json!(last.chars().take(32).collect::<String>());
    }
    out
}

/// Bind a bounded log tail to the session by its actual build marker and
/// start time. Never expose a path, raw UID, unrelated instance or process log.
fn tail(root: &Path, start: i64, end: i64, build: &str) -> Vec<Value> {
    if !regular(&root.join("debug"), true) || !build.starts_with("塘线 ") || build.len() > 28 {
        return vec![];
    }
    let folder = root.join("debug/messages");
    let marker = format!("{build} 已启用");
    let mut found = None;
    for (_, p) in candidates(&folder, "log").into_iter().take(18) {
        let Ok(mut f) = File::open(p) else { continue };
        let mut header = Vec::new();
        if (&mut f).take(16384).read_to_end(&mut header).is_err() {
            continue;
        }
        let matched = header
            .split(|&c| c == b'\n')
            .filter_map(|l| serde_json::from_slice::<Value>(l).ok())
            .any(|row| {
                row["action"] == "MaaPetit_InlandLakeFishing"
                    && row["message"]
                        .as_str()
                        .is_some_and(|s| s.starts_with(&marker))
                    && time(&row["timestamp"]).is_some_and(|at| (at - start).abs() < 4500)
            });
        if !matched {
            continue;
        }
        if found.is_some() {
            return vec![];
        }
        found = Some(f);
    }
    let Some(mut f) = found else { return vec![] };
    let Ok(len) = f.metadata().map(|m| m.len()) else {
        return vec![];
    };
    let from = len.saturating_sub(98_304);
    if f.seek(SeekFrom::Start(from)).is_err() {
        return vec![];
    }
    let mut bytes = Vec::new();
    if f.take(98_304).read_to_end(&mut bytes).is_err() {
        return vec![];
    }
    let mut rows = Vec::new();
    for line in bytes.split(|&c| c == b'\n').rev() {
        if rows.len() >= 180 {
            break;
        }
        let Ok(row) = serde_json::from_slice::<Value>(line) else {
            continue;
        };
        if row["action"] != "MaaPetit_InlandLakeFishing" {
            continue;
        }
        let Some(t) = time(&row["timestamp"]) else {
            continue;
        };
        if t < start - 1500 || t > end + 2000 {
            continue;
        }
        let Some(msg) = row["message"].as_str() else {
            continue;
        };
        let lower = msg.to_ascii_lowercase();
        if [
            "uid",
            "账号",
            "账户",
            "hwnd",
            "口令",
            "pid=",
            "http",
            "token",
            "cookie",
            "密码",
            "玩家编号",
            "路径",
            "\\",
            "截图目录",
            "脚本目录",
            "用户名",
            "ip地址",
        ]
        .iter()
        .any(|s| lower.contains(s))
            || msg
                .split(|c: char| !c.is_ascii_digit())
                .any(|v| v.len() >= 7)
        {
            continue;
        }
        if ![
            "第 ",
            "塘线",
            "鱼塘",
            "抛竿",
            "收竿",
            "钓获",
            "鱼影",
            "落点",
            "水边",
            "浮标",
            "斜走",
            "咬钩",
            "补抛",
            "回到白线",
            "瞄准[",
            "靠岸",
            "巡逻",
            "钓鱼",
            "收线",
            "体力",
        ]
        .iter()
        .any(|s| msg.contains(s))
        {
            continue;
        }
        rows.push(json!({"timestamp":t,"message":msg.chars().take(600).collect::<String>()}));
    }
    rows.reverse();
    rows
}

fn snapshot(
    root: &Path,
    task: Option<i64>,
    running: bool,
    since: Option<i64>,
) -> Result<Value, String> {
    let parent = root.join("config/fishing_stats");
    if !regular(&root.join("config"), true) || !regular(&parent, true) {
        return Ok(Value::Null);
    }
    let mut files = candidates(&parent.join("CN"), "json");
    let default = parent.join("default.json");
    if regular(&default, false) {
        files.push((SystemTime::UNIX_EPOCH, default));
    }
    let mut best: Option<(i64, i64, Value)> = None;
    let mut ambiguous = false;
    for (_, path) in files {
        let Ok(f) = File::open(&path) else { continue };
        let Ok(len) = f.metadata().map(|m| m.len()) else {
            continue;
        };
        if len > 32 * 1024 * 1024 {
            continue;
        }
        let mut buf = Vec::with_capacity(len as usize);
        if f.take(len).read_to_end(&mut buf).is_err() {
            continue;
        }
        let Ok(doc) = serde_json::from_slice::<Value>(&buf) else {
            continue;
        };
        let Some(stem) = path.file_stem().and_then(|x| x.to_str()) else {
            continue;
        };
        let key = if stem == "default" {
            "default".to_string()
        } else {
            format!("CN:{stem}")
        };
        if doc["scope"] != "fishing_stats" || doc["account_key"] != key {
            continue;
        }
        let Some(days) = doc["days"].as_object() else {
            continue;
        };
        for s in days
            .values()
            .flat_map(|v| v["sessions"].as_array())
            .flatten()
        {
            if s["mode"] != "inland_lake" || s["meta"]["cast_strategy"] != "pond_flick_plus" {
                continue;
            }
            let Some(start) = time(&s["started_at"]) else {
                continue;
            };
            let updated = time(&s["ended_at"])
                .or_else(|| time(&s["updated_at"]))
                .unwrap_or(start);
            if running
                && (s["status"] != "running"
                    || task.is_some_and(|id| s["meta"]["maa_task_id"].as_i64() != Some(id))
                    || since.is_some_and(|min| start + 6000 < min)
                    || (task.is_none() && since.is_none()))
            {
                continue;
            }
            if best.as_ref().is_some_and(|(last, _, _)| start < *last) {
                continue;
            }
            if best.as_ref().is_some_and(|(last, _, _)| start == *last) {
                ambiguous = true;
                continue;
            }
            ambiguous = false;
            best = Some((start, updated, project(s, stem == "default")));
        }
    }
    if ambiguous {
        return Ok(Value::Null);
    }
    let Some((start, end, mut data)) = best else {
        return Ok(Value::Null);
    };
    let limit = if running {
        chrono::Utc::now().timestamp_millis()
    } else {
        end
    };
    data["logs"] = json!(tail(
        root,
        start,
        limit,
        data["pond_build"].as_str().unwrap_or_default()
    ));
    Ok(data)
}

pub async fn read(
    task_id: Option<i64>,
    running: bool,
    since: Option<i64>,
) -> Result<Value, String> {
    let root = maapetit_storage::get_app_data_dir()?;
    tokio::task::spawn_blocking(move || snapshot(&root, task_id, running, since))
        .await
        .map_err(|_| "未能读取鱼塘记录".to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};

    struct Sample(PathBuf);
    impl Drop for Sample {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    fn sample() -> Sample {
        static SEQ: AtomicU32 = AtomicU32::new(0);
        let folder = std::env::temp_dir().join(format!(
            "maapetit-su-{}-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&folder).unwrap();
        fs::create_dir_all(folder.join("config/fishing_stats/CN")).unwrap();
        fs::create_dir_all(folder.join("debug/messages")).unwrap();
        Sample(folder)
    }
    fn put(s: &Sample, stem: &str, key: &str, when: &str, status: &str) {
        let doc = json!({"account_key":key,"scope":"fishing_stats","days":{"2026-12-15":{"sessions":[{
            "mode":"inland_lake","status":status,"catches":10,"casts":11,
            "started_at":when,"updated_at":"2026-12-15T19:30:15+08:00",
            "meta":{"maa_task_id":500,"cast_strategy":"pond_flick_plus","pond_build":"塘线 1.2.2","private_key":"omitted"},
            "fish":{"鲤鱼":5,"鲫鱼":2,"金鱼":3}}]}}});
        fs::write(
            s.0.join(format!("config/fishing_stats/{stem}.json")),
            doc.to_string(),
        )
        .unwrap();
    }
    #[test]
    fn device_log_supports_native_providers() {
        for (reported, device) in [
            ("分割 cpu / 鱼影 dml:0", "mixed"),
            ("分割 dml:0 / 鱼影 dml:0", "directml"),
            ("分割 cpu / 鱼影 opencv_dnn", "cpu"),
        ] {
            let p = project(&json!({"meta": {"pond_backend": reported}}), false);
            assert_eq!(p["pond_device"], device);
        }
    }
    #[test]
    fn exact_task_and_time() {
        let a = sample();
        put(
            &a,
            "CN/123456789",
            "CN:123456789",
            "2026-12-15T19:30:10+08:00",
            "running",
        );
        let r = snapshot(&a.0, Some(500), true, None).unwrap();
        assert_eq!(r["casts"], 11);
        assert_eq!(r["fish"][0][0], "鲤鱼");
        assert!(!r.to_string().contains("123456789"));
        assert!(!r.to_string().contains("omitted"));
        assert!(snapshot(&a.0, Some(600), true, None).unwrap().is_null());
        assert!(snapshot(&a.0, None, true, None).unwrap().is_null());
        assert!(snapshot(&a.0, Some(500), true, Some(1999999999999))
            .unwrap()
            .is_null());
    }
    #[test]
    fn no_archives_or_ambiguous_account() {
        let a = sample();
        put(
            &a,
            "CN/123456789.bak",
            "CN:123456789",
            "2026-12-15T19:30:10+08:00",
            "stopped",
        );
        put(
            &a,
            "CN/456123765",
            "CN:wrong",
            "2026-12-15T19:30:10+08:00",
            "stopped",
        );
        assert!(snapshot(&a.0, None, false, None).unwrap().is_null());
        put(
            &a,
            "default",
            "default",
            "2026-12-15T19:30:10+08:00",
            "stopped",
        );
        assert_eq!(snapshot(&a.0, None, false, None).unwrap()["fallback"], true);
        put(
            &a,
            "CN/123456789",
            "CN:123456789",
            "2026-12-15T19:30:10+08:00",
            "stopped",
        );
        assert!(snapshot(&a.0, None, false, None).unwrap().is_null());
    }
    #[test]
    fn bounded_filtered_log_and_original_ledger() {
        let a = sample();
        put(
            &a,
            "default",
            "default",
            "2026-12-15T19:30:10+08:00",
            "stopped",
        );
        let path = a.0.join("config/fishing_stats/default.json");
        let original = fs::read(&path).unwrap();
        let focus = "MaaPetit_InlandLakeFishing";
        let line = |stamp: &str, action: &str, msg: &str| {
            json!({"timestamp":format!("2026-12-15T19:30:{stamp}+08:00"),"action":action,"message":msg}).to_string()+"\n"
        };
        let mut msg = line("10", focus, "塘线 1.2.2 已启用");
        msg += &line("12", focus, "第 1 竿 UID 123456789");
        msg += &line("12", "other", "第 2 竿咬钩");
        msg += &line("13", focus, "第 3 竿已抛出，等待咬钩。");
        msg += &line("50", focus, "第 4 竿咬钩");
        msg += "{";
        fs::write(a.0.join("debug/messages/20261215-5400.log"), &msg).unwrap();
        let r = snapshot(&a.0, None, false, None).unwrap();
        assert_eq!(r["logs"].as_array().unwrap().len(), 2);
        assert_eq!(r["logs"][1]["message"], "第 3 竿已抛出，等待咬钩。");
        assert_eq!(original, fs::read(&path).unwrap());
        fs::write(a.0.join("debug/messages/20261215-5499.log"), msg).unwrap();
        assert_eq!(
            snapshot(&a.0, None, false, None).unwrap()["logs"],
            json!([])
        );
    }
}
