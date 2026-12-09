// 洋食フィード投稿画像テンプレ集（4:5＝1080×1350・静止画）を全面刷新。
// 3人のプロ監査（インフルエンサー／F&B AD／タイポデザイナー）の一致点を反映：
//  ① 料理を主役に（フルブリード or 74%）。料理を小さく額装しない。
//  ② 文字は“ベタ下地の上”で極太（Noto Serif JP Black=minchoBlack）。薄いグラデ頼みにしない。
//  ③ テラコッタは「1枚1焦点」。大面積の塗りは深い #C9542E(slab)、小焦点は #E0673A(accent)。
//  ④ IGグリッドは4:5を中央1:1にクロップ→主役は安全帯 y[150,1200] に収める（上端/下端に核を置かない）。
//  ⑤ 和文＝明朝、ラテン/数字＝Cormorant（欧文専用）。和文をserifで描かない（従来バグの修正）。
//  ⑥ 料理写真は contrast/saturate を足してシズルを立てる。
// 料理名＝disp（16文字以上のみ ｜ で2行、15文字以下は自動フィットで1行）、欧文サブ＝sub（伊語優先）。
import { AbsoluteFill, Img, staticFile } from "remotion";
import { typoPhotos, typoLogoColor } from "./typoData";
import { ytheme } from "./yoshokuTheme";
// ※ Vignette / WarmGlow は「画像の周囲が暗く見える」ため全案から外した（意図的に import しない）。
import { mincho, minchoBlack, serif, Grain, splitLines } from "./yoshokuDesign";

export const FEED_W = 1080;
export const FEED_H = 1350;
export const FEED_DUR = 1; // 静止画（stillで1フレーム抜く）

type P = { storeName?: string; handle?: string; theme?: string; brandLogo?: string; railLabel?: string; kicker?: string };
// 料理を props で差し込むための型。既定は typoData の1品目(dish())だが、it を渡せばその皿を描く。
//   これが無いと「料理ごとに1枚ずつ焼く」たびに typoData.ts を書き換えて再バンドルが必要になり、
//   55品で現実的な時間に収まらない。1回バンドルして props だけ差し替えれば全品を回せる。
type PF = P & { it?: any };
const D = { storeName: "ナガグツ", handle: "@nagagutsu0427", theme: "italian", kicker: "MEAT BAR" };
export const SIDE = 64;

const EMPTY_DISH = { src: "", caption: "", sub: "", story: "", disp: "", desc: "", cut: "" };
export function dish() {
  return typoPhotos[0] || EMPTY_DISH;
}
// n品ぶん取り出す。写真が足りない時は最後の1枚で埋める（枠が空かないように）。
export function dishes(n: number) {
  const p: any[] = typoPhotos.length ? (typoPhotos as any[]) : [EMPTY_DISH];
  return Array.from({ length: n }, (_, i) => p[i] || p[p.length - 1]);
}
export function dispName(d: { disp?: string; caption?: string }) {
  return (d.disp && d.disp.length ? d.disp : (d.caption || ""));
}
export function jlen(s: string) { return Array.from(s || "").length; }

// 料理写真（肉のシズル用に contrast/saturate を付与）。
export const Photo: React.FC<{ src: string; pos?: string; bri?: number; sat?: number; con?: number; style?: React.CSSProperties }> =
  ({ src, pos, bri = 1.10, sat = 1.14, con = 1.06, style }) => (
    <Img src={staticFile(src)} style={{
      width: "100%", height: "100%", objectFit: "cover", objectPosition: pos || "center",
      filter: "brightness(" + bri + ") saturate(" + sat + ") contrast(" + con + ")", ...style,
    }} />
  );

// 幅に合わせて1行に収まるフォントサイズを自動決定（＝“大きさは保ちつつ長い名前は少し詰める”）。
// ｜がある名前は2行として一番長い行で計算する。minPx未満にはしない。
export function fitSize(text: string, maxPx: number, usableW: number, minPx = 46) {
  const arr = splitLines(text); const lines = arr.length ? arr : [text];
  const longest = Math.max(1, ...lines.map(jlen));
  return Math.max(minPx, Math.min(maxPx, Math.floor(usableW / longest)));
}

// 欧文サブ（小・Cormorant・大文字）＋極太明朝の料理名。横組み。
export const HeroName: React.FC<{
  text: string; sub?: string; maxPx: number; usableW: number; color: string;
  subColor: string; align?: "left" | "center"; shadow?: string; minPx?: number;
}> = ({ text, sub, maxPx, usableW, color, subColor, align = "left", shadow, minPx = 46 }) => {
  const arr = splitLines(text); const lines = arr.length ? arr : [text];
  const size = fitSize(text, maxPx, usableW, minPx);
  const subSize = Math.max(20, Math.min(30, Math.round(size * 0.24)));
  return (
    <div style={{ textAlign: align }}>
      {sub ? (
        <div style={{ fontFamily: serif, color: subColor, fontSize: subSize, letterSpacing: 4, textTransform: "uppercase", fontWeight: 600, lineHeight: 1.1, marginBottom: Math.round(size * 0.12), textShadow: shadow }}>{sub}</div>
      ) : null}
      <div style={{ fontFamily: minchoBlack, fontWeight: 900, color, fontSize: size, lineHeight: 1.08, letterSpacing: -1, textShadow: shadow }}>
        {lines.map((l, i) => <div key={i}>{l}</div>)}
      </div>
    </div>
  );
};

// 縦組みの極太明朝（案D用）。availHに合わせてサイズを決め、｜は2列（右→左）で描く。
const VName: React.FC<{ text: string; color: string; maxPx: number; availH: number; shadow?: string }> =
  ({ text, color, maxPx, availH, shadow }) => {
    const arr = splitLines(text); const lines = arr.length ? arr : [text];
    const longest = Math.max(1, ...lines.map(jlen));
    const size = Math.max(48, Math.min(maxPx, Math.floor(availH / longest)));
    return (
      <div style={{ display: "flex", flexDirection: "row-reverse", gap: Math.round(size * 0.1) }}>
        {lines.map((l, i) => (
          <div key={i} style={{ writingMode: "vertical-rl", fontFamily: minchoBlack, fontWeight: 900, color, fontSize: size, letterSpacing: -2, lineHeight: 1, textShadow: shadow }}>{l}</div>
        ))}
      </div>
    );
  };

// 店ロゴ（色付き文字ロゴ typoLogoColor があれば大きめに表示。無ければ明朝の店名＝和文serifバグ回避）。
export const Logo: React.FC<{ storeName: string; tint?: string; h?: number }> = ({ storeName, tint = "#F6EFE0", h = 132 }) => (
  typoLogoColor
    ? <Img src={staticFile(typoLogoColor)} style={{ height: h, width: "auto", maxWidth: 680, objectFit: "contain", filter: "drop-shadow(0 3px 16px rgba(0,0,0,0.6))" }} />
    : <div style={{ fontFamily: mincho, color: tint, fontSize: Math.round(h * 0.72), fontWeight: 700, letterSpacing: 2, lineHeight: 1, textShadow: "0 3px 16px rgba(0,0,0,0.5)" }}>{storeName}</div>
);

// ブランド・ロックアップ（左上・安全帯内）＝大きめ色付きロゴ＋その下に小さなラテンのキッカー。
export const Brand: React.FC<{ storeName: string; accent: string; tint?: string; logoH?: number; kicker?: string; shadow?: string; center?: boolean }> =
  ({ storeName, accent, tint = "#F6EFE0", logoH = 132, kicker = "MEAT BAR", shadow, center = false }) => (
    <div style={{ display: "flex", flexDirection: "column", alignItems: center ? "center" : "flex-start", gap: 10 }}>
      <Logo storeName={storeName} tint={tint} h={logoH} />
      <div style={{ fontFamily: serif, color: accent, fontSize: 20, letterSpacing: 6, textTransform: "uppercase", fontWeight: 600, textShadow: shadow }}>{kicker}</div>
    </div>
  );

export const Handle: React.FC<{ handle: string; color: string; shadow?: string }> = ({ handle, color, shadow }) => (
  <div style={{ position: "absolute", right: SIDE, bottom: 54, fontFamily: serif, color, fontSize: 24, letterSpacing: 3, textShadow: shadow }}>{handle}</div>
);

// 暗幕を“さりげなく”まで薄くしたぶん、文字側の影を二段（近い濃い影＋広い柔らかい影）にして
// 明るい写真の上でも料理名が浮くようにする。＝画面を暗くせずに可読性を確保する。
export const NAME_SHADOW = "0 2px 8px rgba(0,0,0,0.92), 0 6px 28px rgba(0,0,0,0.72)";
// 暗幕グラデを一切かけない案（A・C・F・G）で、文字を写真に直置きしても読ませるための影。
// 画面を暗くする代わりに“文字の周りだけ”を締める：近い濃い影＋中間＋広く柔らかい影の三段。
export const BARE_SHADOW = "0 1px 3px rgba(0,0,0,0.95), 0 3px 12px rgba(0,0,0,0.9), 0 8px 34px rgba(0,0,0,0.8)";

// モルタル（塗り壁/コンクリート）色。真っ黒を避けた“少し明るい黒”。B・G の下地に使う。
export const MORTAR = "#33302C";
export const MORTAR_HI = "#3C3833";
export const MORTAR_LO = "#2A2723";

// 装飾用のワイングラス（線画SVG）。C案の余白埋め・肉バル×ワインの世界観。
const WineGlass: React.FC<{ style?: React.CSSProperties; stroke?: string }> = ({ style, stroke = "#E0673A" }) => (
  <svg viewBox="0 0 60 104" style={style} fill="none" stroke={stroke} strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
    <path d="M13 6 h34 v8 c0 13 -8 23 -17 23 s-17 -10 -17 -23 z" />
    <path d="M14 16 c3 7 9 12 16 12 s13 -5 16 -12" strokeWidth={1.5} opacity={0.55} />
    <line x1="30" y1="37" x2="30" y2="90" />
    <line x1="16" y1="97" x2="44" y2="97" />
  </svg>
);

// 背景除去済みの切り抜き（透過PNG）。fetch_typo が TYPO_CUTOUT=1 で生成した時だけ存在する。
// 料理だけが浮くので、影を自前で付けられる＝H系が“本物の切り抜き”になる。
const Cutout: React.FC<{ src: string; style?: React.CSSProperties }> = ({ src, style }) => (
  <Img src={staticFile(src)} style={{
    width: "100%", height: "100%", objectFit: "contain",
    filter: "drop-shadow(0 26px 34px rgba(60,30,12,0.42)) saturate(1.08) contrast(1.04)",
    ...style,
  }} />
);

// 切り抜きを1枠に描く共通パーツ。cut(透過PNG)があれば切り抜き、無ければ従来の楕円マスク写真へ
// フォールバックする（＝背景除去が動かない環境でもレイアウトは崩れない）。
const CutSlot: React.FC<{ d: any; left: number; top: number; w: number; h: number }> = ({ d, left, top, w, h }) => (
  <div style={{ position: "absolute", left, top, width: w, height: h }}>
    {d.cut ? (
      <Cutout src={d.cut} />
    ) : (
      <div style={{
        width: "100%", height: "100%",
        WebkitMaskImage: "radial-gradient(ellipse 50% 50% at 50% 47%, #000 54%, rgba(0,0,0,0.55) 72%, transparent 88%)",
        maskImage: "radial-gradient(ellipse 50% 50% at 50% 47%, #000 54%, rgba(0,0,0,0.55) 72%, transparent 88%)",
      }}>
        <Photo src={d.src} style={{ filter: "brightness(1.06) saturate(1.06) contrast(1.04) sepia(0.16)" }} />
      </div>
    )}
  </div>
);

// 接地影（紙の上に“置いてある”ように見せる楕円のぼかし影）。
const Ground: React.FC<{ left: number; top: number; w: number; h: number; a?: number }> = ({ left, top, w, h, a = 0.3 }) => (
  <div style={{
    position: "absolute", left, top, width: w, height: h,
    background: "radial-gradient(50% 50% at 50% 50%, rgba(74,42,16," + a + ") 0%, rgba(74,42,16,0) 70%)",
  }} />
);

// 脇役の料理名（枠幅に合わせて必ず1行に収める小さめの極太明朝）。
// 写真の上に直接置く小さめの料理名。影が無いと明るい料理（パスタ・オイル煮など）で
// 白文字が完全に飛ぶので、既定で三段影を付ける。番号も同様に影を持たせ、
// テラコッタのままだと明るい写真で沈むので少し明るい色を既定にする。
export const SmallName: React.FC<{ text: string; w: number; color: string; num?: string; numColor?: string; shadow?: string }> =
  ({ text, w, color, num, numColor = "#FFD0B4", shadow = BARE_SHADOW }) => {
    const one = (text || "").replace(/[｜\n]/g, "");
    const size = Math.max(22, Math.min(38, Math.floor(w / Math.max(1, jlen(one)))));
    return (
      <div style={{ textAlign: "center" }}>
        {num ? <div style={{ fontFamily: serif, color: numColor, fontSize: 19, letterSpacing: 4, fontWeight: 600, marginBottom: 8, textShadow: shadow }}>{num}</div> : null}
        <div style={{ fontFamily: minchoBlack, fontWeight: 900, color, fontSize: size, lineHeight: 1.1, letterSpacing: -0.5, whiteSpace: "nowrap", textShadow: shadow }}>{one}</div>
      </div>
    );
  };

// ①A フルブリード×ボトム暗幕（定番・最強のデフォルト）
export const YoshokuFeedA: React.FC<PF> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker, it }) => {
  const T = ytheme(theme); const d = it || dish();
  return (
    <AbsoluteFill style={{ backgroundColor: T.base }}>
      <Photo src={d.src} />
      {/* 暗幕グラデは一切なし（写真そのまま）。文字は BARE_SHADOW の三段影だけで読ませる。 */}
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={BARE_SHADOW} />
      </div>
      <div style={{ position: "absolute", left: SIDE, right: SIDE, bottom: 128 }}>
        <div style={{ width: 84, height: 6, background: T.accent, marginBottom: 20 }} />
        <HeroName text={dispName(d)} sub={d.sub} maxPx={150} usableW={FEED_W - SIDE * 2} color={T.ink} subColor={T.accent} shadow={BARE_SHADOW} />
        {d.desc ? <div style={{ marginTop: 18, fontFamily: mincho, color: "#F2E7D4", fontSize: 30, lineHeight: 1.6, letterSpacing: 1, textShadow: BARE_SHADOW }}>{d.desc}</div> : null}
      </div>
      <Handle handle={handle} color={T.sub} shadow={BARE_SHADOW} />
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ②B ボトムバンド・エディトリアル（写真＋モルタル色のベタ帯・清潔で読みやすい）
// 下の帯は“真っ黒”をやめ、少し明るいモルタル(コンクリート)色に。料理説明も帯の中へ。
export const YoshokuFeedB: React.FC<PF> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker, it }) => {
  const T = ytheme(theme); const d = it || dish();
  return (
    <AbsoluteFill style={{ backgroundColor: MORTAR }}>
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 940, overflow: "hidden" }}>
        <Photo src={d.src} />
        {/* 上端の暗幕は廃止（周囲を暗くしない）。ロゴは文字影だけで乗せる。 */}
      </div>
      {/* モルタル帯（微かな粒状ムラで“塗り壁”の質感） */}
      <div style={{ position: "absolute", top: 940, left: 0, right: 0, bottom: 0, background: "linear-gradient(180deg, " + MORTAR_HI + " 0%, " + MORTAR + " 60%, " + MORTAR_LO + " 100%)" }} />
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={BARE_SHADOW} />
      </div>
      <div style={{ position: "absolute", left: SIDE, right: SIDE, top: 986, display: "flex" }}>
        <div style={{ width: 6, background: T.accent, alignSelf: "stretch" }} />
        <div style={{ marginLeft: 28, flex: 1 }}>
          <HeroName text={dispName(d)} sub={d.sub} maxPx={88} minPx={38} usableW={FEED_W - SIDE * 2 - 34} color="#F7F1E6" subColor={T.accent} />
          {d.desc ? <div style={{ marginTop: 16, fontFamily: mincho, color: "#D9CFBE", fontSize: 28, lineHeight: 1.62, letterSpacing: 1 }}>{d.desc}</div> : null}
        </div>
      </div>
      <div style={{ position: "absolute", right: SIDE, bottom: 44, fontFamily: serif, color: "rgba(226,216,200,0.8)", fontSize: 23, letterSpacing: 3 }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ③C 雑誌エディトリアル（写真を主役に全面／クリームのキャプション枠を重ねる）
// 旧版は左のテラコッタ面が大きすぎたので廃止。さらにクリームのキャプション枠も“背景色が目立ちすぎる”
// ため廃止し、写真の下をやわらかく沈めて文字を直接置く誌面に変更（写真が主役／文字は左の罫で束ねる）。
export const YoshokuFeedC: React.FC<PF> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker, it }) => {
  const T = ytheme(theme); const d = it || dish();
  const PANEL_W = 792;
  return (
    <AbsoluteFill style={{ backgroundColor: T.base }}>
      <Photo src={d.src} />
      {/* 暗幕グラデは一切なし（写真そのまま）。文字は BARE_SHADOW の三段影だけで読ませる。 */}
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={BARE_SHADOW} />
      </div>

      {/* 誌面のキャプション。クリームのベタ枠も下地グラデも使わず、写真の上に直接組む。
          左のテラコッタ罫だけが“誌面”の骨格を保つ。 */}
      <div style={{ position: "absolute", left: 56, width: PANEL_W, bottom: 74 }}>
        <div style={{ position: "absolute", left: 0, top: 4, bottom: 4, width: 5, background: T.accent, opacity: 0.9 }} />
        <div style={{ paddingLeft: 30 }}>
          <div style={{ fontFamily: mincho, color: T.accent, fontSize: 21, letterSpacing: 6, marginBottom: 12, textShadow: BARE_SHADOW }}>本日のおすすめ</div>
          <div style={{ height: 1, background: "rgba(246,239,224,0.5)", marginBottom: 16, boxShadow: "0 1px 4px rgba(0,0,0,0.8)" }} />
          <HeroName text={dispName(d)} sub={d.sub} maxPx={76} minPx={30} usableW={PANEL_W - 60} color="#F8F1E2" subColor={T.accent} shadow={BARE_SHADOW} />
          {d.desc ? (
            <>
              <div style={{ width: 72, height: 3, background: T.accent, margin: "18px 0 14px" }} />
              <div style={{ fontFamily: mincho, color: "#F6EFE0", fontSize: 26, lineHeight: 1.68, letterSpacing: 1, textShadow: BARE_SHADOW }}>{d.desc}</div>
            </>
          ) : null}
        </div>
      </div>

      <div style={{ position: "absolute", right: SIDE, bottom: 26, fontFamily: serif, color: "#F2E8D6", fontSize: 22, letterSpacing: 3, textShadow: BARE_SHADOW }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ④D 縦組み特大明朝×ハーフ・シズル（右に料理／左は暖色の濃色パネルに縦組み名）
// 料理を右半分にきっちり寄せて左に余白を作る。左は“真っ黒の暗幕”ではなく暖かい濃茶パネル（不気味さ解消）。
export const YoshokuFeedD: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme); const d = dish(); const PANEL = 424;
  return (
    <AbsoluteFill style={{ backgroundColor: T.base }}>
      {/* 右：料理（右へ寄せる＝左に余白） */}
      <div style={{ position: "absolute", top: 0, bottom: 0, left: PANEL, right: 0, overflow: "hidden" }}>
        <Photo src={d.src} />
        {/* 継ぎ目だけやわらかく馴染ませる（暗くしすぎない） */}
        <AbsoluteFill style={{ background: "linear-gradient(90deg, " + T.base + " 0%, " + T.base + "00 12%)" }} />
      </div>
      {/* 左：暖かい濃色パネル（真っ黒を避ける） */}
      <div style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: PANEL, background: "linear-gradient(155deg, #2d2118 0%, #211710 55%, " + T.base + " 100%)" }} />
      <div style={{ position: "absolute", top: PANEL - 400, left: 0, width: 6, height: 0 }} />
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={NAME_SHADOW} />
      </div>
      {d.sub ? <div style={{ position: "absolute", top: 232, left: 40, fontFamily: serif, color: T.accent, fontSize: 24, letterSpacing: 4, textTransform: "uppercase", fontWeight: 600, maxWidth: PANEL - 80 }}>{d.sub}</div> : null}
      <div style={{ position: "absolute", top: 296, left: 46, height: 900 }}>
        <VName text={dispName(d)} color={T.ink} maxPx={120} availH={900} shadow={NAME_SHADOW} />
      </div>
      <div style={{ position: "absolute", left: 40, bottom: 54, fontFamily: serif, color: T.sub, fontSize: 24, letterSpacing: 3 }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ⑤E サイドレール・ブランド（全面写真＋左の縦帯＝グリッドの統一シグネチャ）。
// 左オビの色は rail で差し替え可（テラコッタ/オリーブ/ゴールドのパターンを用意）。
// it / photo は「動画（No.11の1ページ目）から使うため」の任意の差し替え口。
// 省略時は今までどおり typoPhotos[0] と静止画の <Photo> ＝ フィード投稿の見た目は変わらない。
const EBase: React.FC<P & { rail: string; railText?: string; it?: any; photo?: React.ReactNode }> = ({
  storeName = D.storeName, handle = D.handle, theme = D.theme, rail, railText = "#FDF6EA", it, photo, brandLogo,
  railLabel = "NAGAGUTSU · MEAT BAR",
}) => {
  const T = ytheme(theme); const d = it || dish(); const RAIL = 74;
  return (
    <AbsoluteFill style={{ backgroundColor: T.base }}>
      <div style={{ position: "absolute", top: 0, bottom: 0, left: RAIL, right: 0, overflow: "hidden" }}>
        {photo || <Photo src={d.src} />}
        {/* 下端だけ“さりげなく”。以前は 62% から立ち上がり最後は footBase のベタ塗りで、
            下半分がまるごと暗く見えていた。ベタ塗りは廃止し、薄いグラデ一枚だけにする。 */}
        <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0) 0%, rgba(0,0,0,0) 74%, rgba(18,13,8,0.22) 88%, rgba(18,13,8,0.52) 100%)" }} />
      </div>
      <div style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: RAIL, background: rail, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div style={{ writingMode: "vertical-rl", fontFamily: serif, color: railText, fontSize: 22, letterSpacing: 10, textTransform: "uppercase", fontWeight: 600 }}>{railLabel}</div>
      </div>
      <div style={{ position: "absolute", top: 24, left: RAIL + 16 }}>
        {brandLogo
          ? <Img src={staticFile(brandLogo)} style={{ height: 200, width: 380, objectFit: "contain", objectPosition: "left center", filter: "drop-shadow(0 4px 18px rgba(0,0,0,0.6))" }} />
          : <Logo storeName={storeName} h={134} />}
      </div>
      <div style={{ position: "absolute", left: RAIL + 40, right: SIDE, bottom: 150 }}>
        <HeroName text={dispName(d)} sub={d.sub} maxPx={140} usableW={FEED_W - RAIL - 40 - SIDE} color={T.ink} subColor="#F0DFC6" shadow={NAME_SHADOW} />
      </div>
      <Handle handle={handle} color={T.sub} shadow={NAME_SHADOW} />
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};
export const YoshokuFeedE: React.FC<PF> = (p) => <EBase {...p} rail={ytheme(p.theme || D.theme).slab} />;               // テラコッタ
// 案E をそのまま動画の1ページとして使うための入口（料理と写真だけ差し替えられる）。
// 作り直すと似て非なるものになるので、組み方は E 本体を1つだけ持つ。
export const YoshokuFeedEAt: React.FC<P & { it?: any; photo?: React.ReactNode }> = (p) => <EBase {...p} rail={ytheme(p.theme || D.theme).slab} />;
export const YoshokuFeedE2: React.FC<PF> = (p) => <EBase {...p} rail="#4E7A3A" />;                                      // オリーブ/イタリアングリーン
export const YoshokuFeedE3: React.FC<PF> = (p) => <EBase {...p} rail="#B58A2E" />;                                      // 深めゴールド

// ⑥F テラコッタ・リボン販促（全面写真＋「本日のおすすめ」ベタ帯＝集客の顔）
export const YoshokuFeedF: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme); const d = dish();
  return (
    <AbsoluteFill style={{ backgroundColor: T.base }}>
      <Photo src={d.src} />
      {/* 暗幕グラデは一切なし。テラコッタのベタ帯があるので、文字は帯と三段影で読める。 */}
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={BARE_SHADOW} />
      </div>
      {/* 「本日のおすすめ」帯と料理名をぎりぎり下へ＝料理を最大限見せる */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 214, height: 104, background: T.slab, display: "flex", alignItems: "center", justifyContent: "center", boxShadow: "0 14px 40px rgba(0,0,0,0.45)" }}>
        <span style={{ fontFamily: mincho, color: "#FDF6EA", fontSize: 46, fontWeight: 700, letterSpacing: 8 }}>本日のおすすめ</span>
      </div>
      <div style={{ position: "absolute", left: SIDE, right: SIDE, bottom: 52, textAlign: "center" }}>
        <HeroName text={dispName(d)} sub={d.sub} maxPx={92} usableW={FEED_W - SIDE * 2} color={T.ink} subColor="#F0DFC6" align="center" shadow={BARE_SHADOW} />
      </div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ⑦G センターバンド（全面写真の“上”に帯を渡す。B=下ベタ帯 とは構図が別物）
// 写真は上下フルブリードのまま、料理名の帯だけが画面を横切る＝グリッドで目を引く割り込み。
export const YoshokuFeedG: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme); const d = dish();
  const BAND_TOP = 858, BAND_H = 340;
  return (
    <AbsoluteFill style={{ backgroundColor: MORTAR }}>
      <Photo src={d.src} />
      {/* 暗幕グラデは一切なし。モルタルの帯が下地なので、文字は帯の中で読める。 */}
      <div style={{ position: "absolute", top: 24, left: 26 }}>
        <Brand storeName={storeName} accent={T.accent} kicker={kicker} shadow={BARE_SHADOW} />
      </div>
      {/* 中央を横切るモルタルの帯（上下に細いテラコッタ罫） */}
      <div style={{ position: "absolute", left: 0, right: 0, top: BAND_TOP, height: BAND_H, background: "linear-gradient(180deg, " + MORTAR_HI + "F2 0%, " + MORTAR + "F7 100%)", boxShadow: "0 18px 46px rgba(0,0,0,0.45)" }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: BAND_TOP, height: 4, background: T.accent }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: BAND_TOP + BAND_H - 2, height: 2, background: T.accent, opacity: 0.6 }} />
      <div style={{ position: "absolute", left: SIDE, right: SIDE, top: BAND_TOP + 40 }}>
        <HeroName text={dispName(d)} sub={d.sub} maxPx={92} minPx={36} usableW={FEED_W - SIDE * 2} color="#F7F1E6" subColor={T.accent} />
        {d.desc ? <div style={{ marginTop: 14, fontFamily: mincho, color: "#D9CFBE", fontSize: 27, lineHeight: 1.6, letterSpacing: 1 }}>{d.desc}</div> : null}
      </div>
      <div style={{ position: "absolute", right: SIDE, bottom: 46, fontFamily: serif, color: "#F0E6D4", fontSize: 23, letterSpacing: 3, textShadow: BARE_SHADOW }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ── H系＝「切り抜き風」提案（デザイナー3案の合議）───────────────────────────
//  依頼：料理を“切り抜き”に／背景を真っ暗から変更／複数パターン。
//  制約：本パイプラインに背景除去(bg-removal)は無い＝長方形写真しか無い。
//  → 3人の見解：「丸/角丸マスク＋クリーム縁＋落ち影」で“シールを貼った切り抜き感”を作る。
//    背景は真っ黒をやめ、温かいパーチメント/テラコッタ地に。以下3案。
const CREAM = "#F3E7CF";      // パーチメント地
const CREAM_D = "#E9D6B4";    // その陰
const INK_D = "#241A12";      // 濃い焦茶（明るい地の上の文字）

// ⑧H パーチメント×角丸カード（切り抜き風・温かい紙地に料理カードが浮く）
export const YoshokuFeedH: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme); const d = dish();
  const ghost = (d.sub || "MEAT BAR").split(" ")[0];
  return (
    <AbsoluteFill style={{ background: "radial-gradient(120% 90% at 50% 34%, " + CREAM + " 0%, " + CREAM_D + " 100%)" }}>
      {/* 紙の繊維（ごく薄い織り目）＝“紙もの”の質感 */}
      <AbsoluteFill style={{ opacity: 0.05, backgroundImage: "repeating-linear-gradient(90deg, rgba(120,80,40,0.6) 0 1px, transparent 1px 5px), repeating-linear-gradient(0deg, rgba(120,80,40,0.5) 0 1px, transparent 1px 6px)" }} />
      {/* 紙の透かし（ごく薄く） */}
      <div style={{ position: "absolute", top: 320, left: -20, right: -20, textAlign: "center", fontFamily: serif, fontStyle: "italic", fontWeight: 600, color: T.slab, opacity: 0.07, fontSize: 300, lineHeight: 1, whiteSpace: "nowrap", overflow: "hidden" }}>{ghost}</div>
      {/* 紙の内枠（額のマット） */}
      <div style={{ position: "absolute", inset: 28, border: "1px solid rgba(150,110,70,0.35)" }} />
      <div style={{ position: "absolute", top: 96, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
        <Brand storeName={storeName} accent={T.slab} tint={INK_D} logoH={124} kicker={kicker} center />
      </div>

      {/* 接地影（皿の下にふわりと影）＝紙の上に“置いてある”ように見せる */}
      <div style={{ position: "absolute", left: 250, top: 916, width: 580, height: 92, background: "radial-gradient(50% 50% at 50% 50%, rgba(74,42,16,0.34) 0%, rgba(74,42,16,0) 70%)" }} />
      {/* 料理：縁をぼかして紙に溶け込ませる（長方形の“貼った感”を消す）＋紙に合わせた暖色グレーディング */}
      {d.cut ? (
        <div style={{ position: "absolute", left: 96, right: 96, top: 316, height: 650 }}>
          <Cutout src={d.cut} />
        </div>
      ) : (
        <div style={{
          position: "absolute", left: 96, right: 96, top: 322, height: 640,
          WebkitMaskImage: "radial-gradient(ellipse 50% 50% at 50% 47%, #000 54%, rgba(0,0,0,0.55) 72%, transparent 88%)",
          maskImage: "radial-gradient(ellipse 50% 50% at 50% 47%, #000 54%, rgba(0,0,0,0.55) 72%, transparent 88%)",
        }}>
          <Photo src={d.src} bri={1.06} sat={1.06} con={1.04} style={{ filter: "brightness(1.06) saturate(1.06) contrast(1.04) sepia(0.16)" }} />
        </div>
      )}

      <div style={{ position: "absolute", left: 76, right: 76, top: 1012, textAlign: "center" }}>
        <div style={{ display: "inline-block", padding: "5px 16px", border: "1px solid rgba(176,72,31,0.5)", borderRadius: 999, fontFamily: mincho, color: T.slab, fontSize: 20, letterSpacing: 4, marginBottom: 14 }}>本日のおすすめ</div>
        <HeroName text={dispName(d)} sub={d.sub} maxPx={86} minPx={34} usableW={FEED_W - 152} color={INK_D} subColor={T.slab} align="center" />
        {d.desc ? (
          <>
            <div style={{ width: 72, height: 3, background: T.slab, margin: "16px auto 12px" }} />
            <div style={{ fontFamily: mincho, color: "rgba(36,26,18,0.78)", fontSize: 26, lineHeight: 1.62, letterSpacing: 1 }}>{d.desc}</div>
          </>
        ) : null}
      </div>
      <div style={{ position: "absolute", right: SIDE, bottom: 54, fontFamily: serif, color: "rgba(36,26,18,0.6)", fontSize: 24, letterSpacing: 3 }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ⑧H2 丸皿カット（正円マスク＝“お皿を切り抜いた”感・テラコッタ地に大きく1点）
export const YoshokuFeedH2: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme); const d = dish();
  const ghost = (d.sub || "MEAT BAR").split(" ")[0];
  return (
    <AbsoluteFill style={{ background: "radial-gradient(115% 85% at 50% 40%, " + T.accent + " 0%, " + T.slab + " 55%, " + T.base + " 100%)" }}>
      <div style={{ position: "absolute", top: 356, left: -20, right: -20, textAlign: "center", fontFamily: serif, fontStyle: "italic", fontWeight: 700, color: "#FDF6EA", opacity: 0.12, fontSize: 260, lineHeight: 1, whiteSpace: "nowrap", overflow: "hidden" }}>{ghost}</div>
      <div style={{ position: "absolute", top: 104, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
        <Brand storeName={storeName} accent="#FDF6EA" tint="#FDF6EA" logoH={124} kicker={kicker} center shadow={NAME_SHADOW} />
      </div>
      {/* 正円マスク＝丸皿の切り抜き。二重リングで立体感 */}
      {d.cut ? (
        <div style={{ position: "absolute", left: 110, top: 380, width: 860, height: 830 }}>
          <Cutout src={d.cut} style={{ filter: "drop-shadow(0 30px 40px rgba(0,0,0,0.5)) saturate(1.12) contrast(1.05)" }} />
        </div>
      ) : (
        <div style={{ position: "absolute", left: 130, top: 386, width: 820, height: 820, borderRadius: "50%", overflow: "hidden", border: "12px solid rgba(253,246,234,0.92)", boxShadow: "0 40px 80px rgba(0,0,0,0.5)" }}>
          <Photo src={d.src} bri={1.05} sat={1.18} con={1.12} />
        </div>
      )}
      <div style={{ position: "absolute", left: SIDE, right: SIDE, bottom: 96 }}>
        <HeroName text={dispName(d)} sub={d.sub} maxPx={90} usableW={FEED_W - SIDE * 2} color="#FDF6EA" subColor="rgba(253,246,234,0.85)" align="center" shadow={NAME_SHADOW} />
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 54, textAlign: "center", fontFamily: serif, color: "rgba(253,246,234,0.8)", fontSize: 24, letterSpacing: 3 }}>{handle}</div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

// ⑧H3 イメージポスター（切り抜き3品）
// 「お店のポスター」の作法で組む：紙の額 → ロゴ → 見出し → 主役1品を大きく →
// 脇役2品を左右に少し傾けて重ねる → テラコッタのフッター帯で締める。
// 3品を同じ大きさで並べると“一覧表”になり主役が消えるので、意図的に主従をつける。
export const YoshokuFeedH3: React.FC<P> = ({ storeName = D.storeName, handle = D.handle, theme = D.theme, kicker = D.kicker }) => {
  const T = ytheme(theme);
  const [d0, d1, d2] = dishes(3);
  const ghost = (d0.sub || "MEAT BAR").split(" ")[0];
  const FOOT = 132;                       // 下のテラコッタ帯
  return (
    <AbsoluteFill style={{ background: "radial-gradient(120% 90% at 50% 30%, " + CREAM + " 0%, " + CREAM_D + " 100%)" }}>
      {/* 紙の質感（織り目）＋大きな透かし文字＝ポスターの“刷り物”感 */}
      <AbsoluteFill style={{ opacity: 0.05, backgroundImage: "repeating-linear-gradient(90deg, rgba(120,80,40,0.6) 0 1px, transparent 1px 5px), repeating-linear-gradient(0deg, rgba(120,80,40,0.5) 0 1px, transparent 1px 6px)" }} />
      <div style={{ position: "absolute", top: 430, left: -20, right: -20, textAlign: "center", fontFamily: serif, fontStyle: "italic", fontWeight: 600, color: T.slab, opacity: 0.055, fontSize: 300, lineHeight: 1, whiteSpace: "nowrap", overflow: "hidden" }}>{ghost}</div>
      {/* ポスターの二重罫（外に細・内に極細） */}
      <div style={{ position: "absolute", inset: 26, border: "2px solid rgba(150,110,70,0.45)" }} />
      <div style={{ position: "absolute", inset: 38, border: "1px solid rgba(150,110,70,0.28)" }} />

      {/* ロゴ（中央・上） */}
      <div style={{ position: "absolute", top: 74, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
        <Brand storeName={storeName} accent={T.slab} tint={INK_D} logoH={118} kicker={kicker} center />
      </div>

      {/* 見出し帯：左右に罫を引いた「本日のおすすめ」＝ポスターの惹句 */}
      <div style={{ position: "absolute", top: 244, left: 120, right: 120, display: "flex", alignItems: "center", gap: 18 }}>
        <div style={{ flex: 1, height: 1, background: "rgba(176,72,31,0.45)" }} />
        <div style={{ fontFamily: mincho, color: T.slab, fontSize: 26, letterSpacing: 10, fontWeight: 700 }}>本日のおすすめ</div>
        <div style={{ flex: 1, height: 1, background: "rgba(176,72,31,0.45)" }} />
      </div>

      {/* 主役（1品目）：中央に大きく。接地影で紙の上に置いた見え方に。 */}
      <Ground left={310} top={646} w={460} h={74} a={0.3} />
      <CutSlot d={d0} left={252} top={296} w={576} h={392} />
      <div style={{ position: "absolute", left: 110, right: 110, top: 702, textAlign: "center" }}>
        <HeroName text={dispName(d0)} sub={d0.sub} maxPx={64} minPx={30} usableW={FEED_W - 220} color={INK_D} subColor={T.slab} align="center" />
      </div>

      {/* 脇役（2・3品目）：左右にわずかに傾けて配置＝“貼ったポスター”のリズム */}
      <Ground left={140} top={1046} w={252} h={52} a={0.24} />
      <Ground left={688} top={1046} w={252} h={52} a={0.24} />
      <div style={{ position: "absolute", left: 78, top: 838, width: 356, height: 244, transform: "rotate(-3deg)" }}>
        <CutSlot d={d1} left={0} top={0} w={356} h={244} />
      </div>
      <div style={{ position: "absolute", left: 646, top: 838, width: 356, height: 244, transform: "rotate(3deg)" }}>
        <CutSlot d={d2} left={0} top={0} w={356} h={244} />
      </div>
      <div style={{ position: "absolute", left: 78, width: 356, top: 1098 }}>
        <SmallName text={dispName(d1)} w={356} color={INK_D} />
      </div>
      <div style={{ position: "absolute", left: 646, width: 356, top: 1098 }}>
        <SmallName text={dispName(d2)} w={356} color={INK_D} />
      </div>

      {/* フッター帯（テラコッタ）＝ポスターの署名欄 */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: FOOT, background: T.slab }} />
      <div style={{ position: "absolute", left: 0, right: 0, bottom: FOOT - 1, height: 3, background: "rgba(253,246,234,0.5)" }} />
      <div style={{ position: "absolute", left: 74, right: 74, bottom: 46, display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <span style={{ fontFamily: mincho, color: "#FDF6EA", fontSize: 30, fontWeight: 700, letterSpacing: 4 }}>{storeName}</span>
        <span style={{ fontFamily: serif, color: "rgba(253,246,234,0.9)", fontSize: 26, letterSpacing: 4 }}>{handle}</span>
      </div>
      <Grain opacity={0.05} />
    </AbsoluteFill>
  );
};

export const FEED_COMPS: { id: string; label: string; comp: React.FC<PF> }[] = [
  { id: "YoshokuFeedA", label: "フィード案A・フルブリード(暗幕なし)", comp: YoshokuFeedA },
  { id: "YoshokuFeedB", label: "フィード案B・ボトムバンド・エディトリアル", comp: YoshokuFeedB },
  { id: "YoshokuFeedC", label: "フィード案C・雑誌エディトリアル(キャプション枠)", comp: YoshokuFeedC },
  { id: "YoshokuFeedE", label: "フィード案E・サイドレール(テラコッタ帯)", comp: YoshokuFeedE },
  { id: "YoshokuFeedE2", label: "フィード案E2・サイドレール(オリーブ帯)", comp: YoshokuFeedE2 },
  { id: "YoshokuFeedE3", label: "フィード案E3・サイドレール(ゴールド帯)", comp: YoshokuFeedE3 },
];
