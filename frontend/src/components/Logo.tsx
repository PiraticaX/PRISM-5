/** QIRIS mark exactly as supplied: object-fit contain (no stretch, crop, recolour or redraw). */
export function Logo({ size = 30, variant = "mark" }: { size?: number; variant?: "mark" | "full" }) {
  const src = variant === "mark" ? "/brand/qiris-mark.png" : "/brand/qiris-lockup.jpg";
  return <img src={src} alt="QIRIS" style={{ height: size, width: variant === "mark" ? size : "auto", maxWidth: variant === "full" ? size * 4 : undefined, objectFit: "contain" }} />;
}
