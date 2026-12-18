import { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { versionVariants, versions, type VariantMeta } from './flow';

type Props = {
  versionKey: string;
  editionKey: string;
  disabled: boolean;
  onSelectVersion: (version: string) => void;
  onSelectEdition: (version: string, edition: string) => void;
};

/**
 * Two-stage top-right selector:
 * 1) Version pill (`0.1.7` .. `0.1.2`)
 * 2) Adjacent Mode pill (`O Oizys` / `E Erebos`, `H Hypnos`, `M Morpheus` / `A`, `C`, `D` / `O Olympian`, `T Titan`, `P Primordial`)
 * Zero remarks or descriptions on modes. Selecting a multi-mode version hands focus smoothly to the Mode menu.
 */
export function StrategyPicker({
  versionKey,
  editionKey,
  disabled,
  onSelectVersion,
  onSelectEdition,
}: Props) {
  const versionEntries = Object.entries(versions);
  const variants: readonly VariantMeta[] = versionVariants(versionKey);
  const activeVariant = variants.find(v => v.id === editionKey) ?? variants[0];

  const verListId = useId();
  const modeListId = useId();
  const [openMenu, setOpenMenu] = useState<'version' | 'mode' | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);

  const holder = useRef<HTMLDivElement>(null);
  const verTrigger = useRef<HTMLButtonElement>(null);
  const modeTrigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!openMenu) return;
    const onOutside = (e: PointerEvent) => {
      if (!holder.current?.contains(e.target as Node)) setOpenMenu(null);
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        const prev = openMenu;
        setOpenMenu(null);
        (prev === 'mode' ? modeTrigger.current : verTrigger.current)?.focus({ preventScroll: true });
      }
    };
    document.addEventListener('pointerdown', onOutside, true);
    window.addEventListener('keydown', onEsc, true);
    return () => {
      document.removeEventListener('pointerdown', onOutside, true);
      window.removeEventListener('keydown', onEsc, true);
    };
  }, [openMenu]);

  useEffect(() => {
    if (disabled) setOpenMenu(null);
  }, [disabled]);

  const openVersionMenu = () => {
    if (disabled) return;
    setActiveIdx(Math.max(0, versionEntries.findIndex(([k]) => k === versionKey)));
    setOpenMenu('version');
  };

  const openModeMenu = () => {
    if (disabled || variants.length === 0) return;
    setActiveIdx(Math.max(0, variants.findIndex(v => v.id === activeVariant?.id)));
    setOpenMenu('mode');
  };

  const pickVersion = (ver: string) => {
    if (disabled) return;
    onSelectVersion(ver);
    const nextModes = versionVariants(ver);
    if (nextModes.length > 1) {
      setActiveIdx(0);
      setOpenMenu('mode');
      modeTrigger.current?.focus({ preventScroll: true });
    } else {
      setOpenMenu(null);
      verTrigger.current?.focus({ preventScroll: true });
    }
  };

  const pickMode = (modeId: string) => {
    if (disabled) return;
    onSelectEdition(versionKey, modeId);
    setOpenMenu(null);
    modeTrigger.current?.focus({ preventScroll: true });
  };

  return (
    <div
      className="sf-pick-group"
      ref={holder}
      onBlur={e => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setOpenMenu(null);
      }}
    >
      {/* 1. Version Pill */}
      <div className="sf-pick-wrap" title={disabled ? '任务结束后可切换策略版本' : '选择策略版本'}>
        <button
          type="button"
          ref={verTrigger}
          className={'sf-pick-trigger sf-pick-ver' + (openMenu === 'version' ? ' is-open' : '')}
          disabled={disabled}
          role="combobox"
          aria-label="策略版本"
          aria-expanded={openMenu === 'version'}
          aria-controls={openMenu === 'version' ? verListId : undefined}
          onClick={() => (openMenu === 'version' ? setOpenMenu(null) : openVersionMenu())}
          onKeyDown={e => {
            if (e.key === 'Tab') {
              setOpenMenu(null);
              return;
            }
            if (!['ArrowUp', 'ArrowDown', 'Home', 'End', 'Enter', ' '].includes(e.key)) return;
            e.preventDefault();
            e.stopPropagation();
            if (openMenu !== 'version') {
              openVersionMenu();
              return;
            }
            if (e.key === 'Enter' || e.key === ' ') {
              const target = versionEntries[activeIdx];
              if (target) pickVersion(target[0]);
            } else if (e.key === 'Home') {
              setActiveIdx(0);
            } else if (e.key === 'End') {
              setActiveIdx(versionEntries.length - 1);
            } else {
              setActiveIdx(i => (i + (e.key === 'ArrowDown' ? 1 : -1) + versionEntries.length) % versionEntries.length);
            }
          }}
        >
          <span className="sf-pick-ver-text">{versions[versionKey] ?? versionKey}</span>
          <ChevronDown size={13} className="sf-pick-caret" aria-hidden="true" />
        </button>

        {openMenu === 'version' && (
          <div
            id={verListId}
            role="listbox"
            aria-label="策略版本"
            className="sf-pick-pop"
            onMouseDown={e => e.preventDefault()}
          >
            {versionEntries.map(([ver, label], idx) => {
              const isSelected = ver === versionKey;
              return (
                <button
                  type="button"
                  key={ver}
                  role="option"
                  aria-selected={isSelected}
                  className={
                    'sf-pick-row' +
                    (isSelected ? ' is-selected' : '') +
                    (idx === activeIdx ? ' is-active' : '')
                  }
                  onPointerMove={() => setActiveIdx(idx)}
                  onClick={() => pickVersion(ver)}
                >
                  <span className="sf-pick-row-label">{label}</span>
                  {isSelected && <Check size={14} className="sf-pick-check" aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 2. Mode Pill (directly after Version, no remarks) */}
      {activeVariant && (
        <div className="sf-pick-wrap" title={disabled ? '任务结束后可切换策略模式' : '选择策略模式'}>
          <button
            type="button"
            ref={modeTrigger}
            className={'sf-pick-trigger sf-pick-mode' + (openMenu === 'mode' ? ' is-open' : '')}
            disabled={disabled}
            role="combobox"
            aria-label="策略模式"
            aria-expanded={openMenu === 'mode'}
            aria-controls={openMenu === 'mode' ? modeListId : undefined}
            onClick={() => (openMenu === 'mode' ? setOpenMenu(null) : openModeMenu())}
            onKeyDown={e => {
              if (e.key === 'Tab') {
                setOpenMenu(null);
                return;
              }
              if (!['ArrowUp', 'ArrowDown', 'Home', 'End', 'Enter', ' '].includes(e.key)) return;
              e.preventDefault();
              e.stopPropagation();
              if (openMenu !== 'mode') {
                openModeMenu();
                return;
              }
              if (e.key === 'Enter' || e.key === ' ') {
                const target = variants[activeIdx];
                if (target) pickMode(target.id);
              } else if (e.key === 'Home') {
                setActiveIdx(0);
              } else if (e.key === 'End') {
                setActiveIdx(variants.length - 1);
              } else {
                setActiveIdx(i => (i + (e.key === 'ArrowDown' ? 1 : -1) + variants.length) % variants.length);
              }
            }}
          >
            <span className="sf-pick-letter" aria-hidden="true">{activeVariant.letter}</span>
            <span className="sf-pick-mode-name">{activeVariant.label}</span>
            <ChevronDown size={13} className="sf-pick-caret" aria-hidden="true" />
          </button>

          {openMenu === 'mode' && (
            <div
              id={modeListId}
              role="listbox"
              aria-label="策略模式"
              className="sf-pick-pop sf-pick-pop-mode"
              onMouseDown={e => e.preventDefault()}
            >
              {variants.map((item, idx) => {
                const isSelected = item.id === activeVariant.id;
                return (
                  <button
                    type="button"
                    key={item.id}
                    role="option"
                    aria-selected={isSelected}
                    className={
                      'sf-pick-row' +
                      (isSelected ? ' is-selected' : '') +
                      (idx === activeIdx ? ' is-active' : '')
                    }
                    onPointerMove={() => setActiveIdx(idx)}
                    onClick={() => pickMode(item.id)}
                  >
                    <span className="sf-pick-row-main">
                      <span className="sf-pick-letter" aria-hidden="true">{item.letter}</span>
                      <span className="sf-pick-row-name">{item.label}</span>
                    </span>
                    {isSelected && <Check size={14} className="sf-pick-check" aria-hidden="true" />}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
