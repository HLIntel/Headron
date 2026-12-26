const LONGEST = 600;

/** Text from a receipt is untrusted: hidden and direction-changing characters are shown as a replacement mark. */
export function plain(text: string): string {
  const visible = text.replace(/\s+/gu, " ").replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Cn}]/gu, "\uFFFD");
  const points = Array.from(visible.slice(0, LONGEST * 2));
  return points.length > LONGEST ? `${points.slice(0, LONGEST).join("")}…` : visible;
}
