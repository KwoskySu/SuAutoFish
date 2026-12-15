// SPDX-License-Identifier: AGPL-3.0-only
using System.Collections.Generic;
namespace SuAutoFish {
  internal static class Catalog {
    internal static readonly Dictionary<string,string> Stock = new Dictionary<string,string> {
      { "main.py", "45B3FAB2D83DF8819FA3C058385993123652277B293090B2801252241F5646E9" },
      { "action\\inland_lake_fishing.py", "511B6B1EC451FF6CDFB948CC9F8E54316E6FB943CFB61F9A7837AC86906D771F" },
    };
    internal static readonly Dictionary<string,string> Modules = new Dictionary<string,string> {
      { "action\\pond_flick_plus.py", "63B129A13FA931D9292E15C12D57B6283CD166B8B97BB15DDAB7F24A8FA5B3A5" },
      { "pond_plus_boost.py", "9888F25B44783D28F3780B5B8F7C6C745437ABC9DFDEDA34676D884A0CBB4528" },
      { "pond_plus_vision.py", "7FBABF5016BB57C7E5774E4812550472E9737D712605801620F8A2CD18CE2AB4" },
    };
    internal static readonly Dictionary<string,string> Legacy = new Dictionary<string,string> {
      { "action\\pond_flick_plus.py", "DB9594C9E4CFECD6BADD59815E17E35BC23C4460867D5EFEA78BF970064ADFAE" },
      { "pond_plus_boost.py", "A53617B6DBB200E731F526C296105FF47EEFD3210D3AC156328B7B5A511D8BA0" },
      { "pond_plus_vision.py", "4CB587A1253CC7829E1F4280D8666251CF52B537C62CB5286742C8F95C1B604C" },
    };
    internal static readonly Dictionary<string,string> Previous = new Dictionary<string,string> {
      { "action\\pond_flick_plus.py", "19769EC7D97F0C20CA1EE35C06DE679022B29732787E344A3B468D97A68E6C91" },
      { "pond_plus_boost.py", "A53617B6DBB200E731F526C296105FF47EEFD3210D3AC156328B7B5A511D8BA0" },
      { "pond_plus_vision.py", "4CB587A1253CC7829E1F4280D8666251CF52B537C62CB5286742C8F95C1B604C" },
      { "main.py", "EA552E8EFFE079E77E925632A436A1A8098C5738772558D103C876DF97D06321" },
      { "action\\inland_lake_fishing.py", "6D281E252DBFFD801476FF6D630373A3FBB3842798C9E9FFD992FFB0B473DCB8" },
    };
    internal static readonly Dictionary<string,string> Dependencies = new Dictionary<string,string> {
      { "MaaPetit.exe", "7437626ED13F6C575461D2724A0B8C51FEE4AFE1D87D087733ED8D6627D37400" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\inland_fishing_vision.py", "8AC100695EF280D636521F2A88674E95202625F8A2BAD3A42B473C6F22E17011" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\ort_ctypes.py", "E911E40A438510E61E45C3F823988B8D7F779EC8530377961DEF327077547E37" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\coastal_vision.py", "FC8F37EC4FA5569EE182A527EFB4EBA395A067C234B19114D2C1ECCA0EE3D06B" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\inland_ai.py", "14177B6329868BF783A6EEA6C98F8CB1B7539F5F41069B37807DF313D3AE35FE" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\coastal_ai.py", "87664B7EC2485DCEB36A66449EF0C1A2AE6E8751A3E5A03223C95E65F4CC1E7D" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\line_contour.py", "2C050EB997327E8A8FB73EF2FB03992E87DBCC66CAEDA6D02CA7F695B228887B" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_shared.py", "972E0438A009610DB0FA51AB4266B132302808A8008B3F8CE36E98B60C047CDE" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_vision.py", "0DF24FCC11D948B3040063FA0875550836713400CEC53DA4DA6C85B4D01D7E9A" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\line_route.py", "ED79F17C98907A050C8E22DE97F7E8BA163438CE6998F65EAE4965E9C0F499E8" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\task_control.py", "83E9E12BD6685058E209E839D79A83B6F51EEAD37341F43226DBA143A6D29263" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_stats.py", "2D92760A0B8F92D1AACACC6587766DF1ABE30A3DEBFBC7A304FB6CA14CF25EF7" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\daily\\runtime.py", "1973D348A7EAE1651E72C3C67263A62E7AFFF9949A60EE1874940416646E3C51" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\controller.py", "08A6B91FD94DA0D52C2867AF44381D570AB5F16A0F781BF5F514C4BCF702D6DB" },
    };
    internal static readonly Dictionary<string,string> Stock7 = new Dictionary<string,string> {
      { "main.py", "9DB0D3E07A7F05B3BEEED1FD7B951BEA2A8D76D183E67F5A86E6AC6C78BA61C8" },
      { "action\\inland_lake_fishing.py", "A5CF7D38776D5C2A69C65A192B92DE0CF6CF03449AC45703C44903B105C043E1" },
    };
    internal static readonly Dictionary<string,string> Dependencies7 = new Dictionary<string,string> {
      { "MaaPetit.exe", "7478AD7AA1DC83CFC1AF097DF6559BA50EF8C65D5CB3282C22C344F78640EC3F" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\inland_fishing_vision.py", "2B8ACBBD4781009DEE14E4BAA81DFD907419C187208ACD625CE20107C3A7008D" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\ort_ctypes.py", "EF15C8233581535B8C9B224B94C0E24E35766A362F34506276D1C25723858E49" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\coastal_vision.py", "95241FA59769AEC72647D2C0EAD3E94A81056AC4E4CB2B0B4CA2D6E0743728F4" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\inland_ai.py", "BE8FBB482D2D4519A550AD30B951C788C9F67AB87E01A89813E2DFE255474E5F" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\coastal_ai.py", "A8F8B83311887B124A91A08F220323E37132C7A328E9AA493B8C355A7FE7BC09" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\line_contour.py", "5FB03C8B11823BEDC724C5D64CB931CFC3D71A56B8C6C62D8ED23CEF69346DDE" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_shared.py", "972E0438A009610DB0FA51AB4266B132302808A8008B3F8CE36E98B60C047CDE" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_vision.py", "B8A165AA5D55E8538618A187970D2312A4107CFA83AFDFE28B55B3A4F639E9B0" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\line_route.py", "ED79F17C98907A050C8E22DE97F7E8BA163438CE6998F65EAE4965E9C0F499E8" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\task_control.py", "6EA141E46420F3FD87FFDA72CA775EB353F52287960173DB7C3167BD63CD3E52" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\fishing_stats.py", "B2429AC8C1CD09C2B04E1104D5FDA2125F6C4950E6A3CFF0B1DFE93F522A1EA7" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\daily\\runtime.py", "C507613795D4F2C3B5D6048E51FE7F0E7E14569C7EFA16702BD37D37F30EA343" },
      { "python\\Lib\\site-packages\\maapetit\\agent\\navigation\\controller.py", "E7A261EB40E78F7879DCFFC2356B81EA44B0CD5D54BB41CF7946B8509DED8C44" },
    };
  }
}
