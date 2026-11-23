export type MotionDuration = "map" | "map-fit";

/** Reads the shared CSS motion tokens as millisecond values for MapLibre. */
export function motionDuration(name: MotionDuration): number {
  const raw = getComputedStyle(document.documentElement)
    .getPropertyValue(`--motion-duration-${name}`)
    .trim();
  const milliseconds = Number.parseFloat(raw);
  if (!Number.isFinite(milliseconds)) {
    throw new Error(`Motion duration token is missing: ${name}`);
  }
  return milliseconds;
}
