// 洋食⑩本日OPEN／ご予約：ストーリーの締め。開店の合図→情緒コピー→予約導線(CTA)で行動につなげる。
// 役割＝“最後まで見た人”を来店・予約へ。1本の物語の着地点。
// 変更点: ズーム抑制(寄りすぎ解消)／弱いキャッチ→「〜コスパ良く日常に贅沢を〜」／フッターは店舗ロゴ(横型)。
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, interpolate, Easing } from "remotion";
import { typoPhotos, typoMusic, typoMusicStart } from "./typoData";
import { ytheme } from "./yoshokuTheme";
import {
  mincho, serif, clamp, SAFE, rise, drawW, fade,
  Grain, Vignette, PhotoLayer, StoreLogo, fitOneLine,
} from "./yoshokuDesign";

export const YOPEN_DUR = 300; // 10s

export const YoshokuOpen: React.FC<{ storeName?: string; handle?: string; theme?: string; openText?: string; reserveText?: string; tagline?: string }> = ({
  storeName = "ナガグツ", handle = "@nagagutsu0427", theme = "italian",
  openText = "", reserveText = "ご予約はプロフィールのリンクから",
  tagline = "〜コスパ良く日常に贅沢を〜",
}) => {
  const f = useCurrentFrame();
  const DUR = YOPEN_DUR;
  const T = ytheme(theme);
  const hero = typoPhotos[0] || { src: "", caption: "" };

  // 営業時間はスプシが正。openTextが渡れば「OPEN 17:00」等を大きく、無ければ嘘の時刻を出さず中立表示。
  const bigText = (openText && openText.trim()) ? openText.trim() : "本日も、営業中。";
  // 「本日も、営業中。」が“営業/中。”で途中改行して割れていた。字間(letterSpacing)分も差し引いて
  // 1行に必ず収まるフォントサイズを算出し、whiteSpace:nowrap で1行固定にする（文字途中の改行を禁止）。
  const bigLS = 6; // letterSpacing(px)
  const bigChars = Array.from(bigText.replace(/[｜\n]/g, "")).length;
  const bigSize = fitOneLine(bigText, 120, 1080 - SAFE.side * 2 - bigLS * bigChars - 24, 56);
  const openScale = interpolate(f, [30, 54], [0.82, 1], { ...clamp, easing: Easing.out(Easing.back(1.3)) });
  const lineW = drawW(f, 50, 260, 30);

  return (
    <AbsoluteFill style={{ backgroundColor: T.base, fontFamily: mincho }}>
      <Audio src={staticFile(typoMusic)} startFrom={Math.round((typoMusicStart || 0) * 30)} volume={(ff) => interpolate(ff, [0, 16, DUR - 24, DUR], [0, 0.82, 0.82, 0], clamp)} />

      {/* 背景：料理写真（ズーム抑制）＋暗幕 */}
      <AbsoluteFill style={{ opacity: fade(f, 0, 16) }}>
        <PhotoLayer src={hero.src} frame={f} dur={DUR} from={1.04} to={1.10} brightness={0.7} sat={1.05} />
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "linear-gradient(180deg, " + T.base + "CC 0%, " + T.base + "4D 34%, " + T.base + "66 60%, " + T.base + "F2 100%)" }} />
      <Vignette strength={0.5} />
      <Grain />


      {/* 金のヘアライン枠（上のMEAT BARラベルは削除） */}
      <div style={{ position: "absolute", inset: 74, border: "1px solid " + T.accent + "55", borderRadius: 8, opacity: fade(f, 16) * 0.75 }} />

      {/* 中央：OPEN（実データ or 中立）＋ 情緒コピー */}
      <AbsoluteFill style={{ display: "flex", alignItems: "center", justifyContent: "center", flexDirection: "column", padding: "0 " + SAFE.side + "px" }}>
        <div style={{ fontFamily: serif, color: "#FFFFFF", fontSize: bigSize, fontWeight: 700, letterSpacing: bigLS, whiteSpace: "nowrap", textAlign: "center", lineHeight: 1.15, opacity: fade(f, 30), transform: "scale(" + openScale + ")", textShadow: "0 4px 26px rgba(0,0,0,0.7)" }}>{bigText}</div>
        <div style={{ marginTop: 24, width: lineW, height: 2, background: T.accent }} />
        <div style={{ marginTop: 26, fontFamily: mincho, color: "#F4ECDB", fontSize: 46, fontWeight: 600, letterSpacing: 4, textAlign: "center", textShadow: "0 2px 16px rgba(0,0,0,0.6)", ...rise(f, 58, { dist: 16 }) }}>{tagline}</div>
      </AbsoluteFill>

      {/* 下部テキストの可読性確保：薄い暗幕（料理写真が明るくても文字が沈まないように）。
         以前「本日の一皿：…」「予約・アクセス…」が薄すぎて読めなかった対策。 */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 580, background: "linear-gradient(180deg, " + T.base + "00 0%, " + T.base + "99 52%, " + T.base + "E6 100%)", opacity: fade(f, 80), pointerEvents: "none" }} />

      {/* 下：料理名＋予約CTA（フッターと干渉しない高さに） */}
      <div style={{ position: "absolute", left: SAFE.side, right: SAFE.side, bottom: SAFE.bottom + 96, textAlign: "center", opacity: fade(f, 84) }}>
        <div style={{ fontFamily: mincho, color: "#FBF4E4", fontSize: fitOneLine("本日の一皿：" + (hero.caption || ""), 52, 1080 - SAFE.side * 2, 26), letterSpacing: 2, marginBottom: 18, whiteSpace: "nowrap", textShadow: "0 2px 14px rgba(0,0,0,0.9), 0 0 3px rgba(0,0,0,0.7)" }}>本日の一皿：{(hero.caption || "").replace(/[｜\n]/g, "")}</div>
        <div style={{ display: "inline-block", padding: "13px 32px", border: "1px solid " + T.accent + "99", borderRadius: 999, background: "rgba(0,0,0,0.45)" }}>
          <span style={{ fontFamily: mincho, color: "#F6E8C8", fontSize: 30, letterSpacing: 2, textShadow: "0 1px 6px rgba(0,0,0,0.8)" }}>{reserveText}</span>
        </div>
      </div>

      {/* フッター：店舗ロゴ（横型）＋ハンドル */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: SAFE.bottom - 150, display: "flex", flexDirection: "column", alignItems: "center", gap: 8, opacity: interpolate(f, [DUR - 54, DUR - 36], [0, 1], clamp) }}>
        <StoreLogo storeName={storeName} height={80} />
        <div style={{ fontFamily: serif, color: T.accent, fontSize: 24, letterSpacing: 5 }}>{handle}</div>
      </div>
    </AbsoluteFill>
  );
};
