// 洋食おしゃれテンプレ共通の配色・小道具。YoshokuDish系（イタリアン/フレンチ/中立）で共有。
// 和の暖簾/短冊/筆文字は一切使わない。金・生成り・黒基調＋セリフ体で「トラットリア〜肉バル」の質感。
export type YTheme = { base: string; ink: string; sub: string; line: string; accent: string; slab: string; label: string; footBase: string };
// slab = 大面積のベタ塗り用の少し深いテラコッタ（accentをそのまま面で使うとオレンジが強く安っぽく浮くため）。

export const YTHEMES: Record<string, YTheme> = {
  // フレンチ＝GOLD：黒×金×生成り
  french:  { base: "#0c0c0e", ink: "#F5F0E6", sub: "#CBB98F", line: "#C9A24B", accent: "#E7C873", slab: "#A8801F", label: "BISTRO FRANÇAIS", footBase: "#0a0a0c" },
  // イタリアン：温かみのある生成り×クリーム地に、差し色＝テラコッタ（肉バルの熱量／焦点色）。
  // accent/line を淡クリームから暖赤テラコッタへ変更＝仕切り線・店名・帯が背景に溶けず前に出る。
  // 差し色は全て暗色地の上でのみ使うため、暖赤でも視認性は十分（ink=クリーム, sub=タンとの3階層）。
  italian: { base: "#17110b", ink: "#F6EFE0", sub: "#D6C4A0", line: "#C0562F", accent: "#E0673A", slab: "#C9542E", label: "MEAT BAR", footBase: "#120d08" },
  // italian と色は同一・ラテンのキッカー(label)だけ各店に。新店がナガグツの "MEAT BAR" を流用しないため。
  italianbar: { base: "#17110b", ink: "#F6EFE0", sub: "#D6C4A0", line: "#C0562F", accent: "#E0673A", slab: "#C9542E", label: "ITALIAN BAR", footBase: "#120d08" },
  craftbeer:  { base: "#17110b", ink: "#F6EFE0", sub: "#D6C4A0", line: "#C0562F", accent: "#E0673A", slab: "#C9542E", label: "CRAFT BEER", footBase: "#120d08" },
  // 既定：ニュートラルな上品ダーク
  neutral: { base: "#111113", ink: "#F2EFEA", sub: "#BFB9AE", line: "#CBB98F", accent: "#E4D6B4", slab: "#9C7A46", label: "RESTAURANT", footBase: "#0d0d0f" },
  // 和モダン＝鮨処すさび湯（京町家・上品）：墨(base)×生成り(ink)×漆金(line/accent)、差し色は弁柄格子(slab)。
  // 洋のオレンジ/クリームを廃し、落ち着いた金と暖かい生成りで「京の上質を気軽に」の質感。
  wamodan: { base: "#141010", ink: "#F4EDDD", sub: "#CBBE9F", line: "#B4894B", accent: "#D8B36A", slab: "#7B3B2E", label: "SUSHI · KYOTO", footBase: "#100c0c" },
};

export const yclamp = { extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const };

// 洋食テンプレ共通の長さ（8秒＝240f）。音楽フェードもこれに合わせる。
export const Y_DUR = 240;

export function ytheme(name?: string): YTheme {
  return YTHEMES[name || "neutral"] || YTHEMES.neutral;
}
