// Two riders on the way to the same stopped car: one is warned, one is not. This is
// arithmetic with assumed values, not a measurement. No page access here.

export const START_M = 400; // where the warned rider hears it, as in the other demonstrations
export const ASSUMED = {
  reactionS: 1.5,
  gentle: 2.5, // m/s²; the warned rider has time
  hard: { dry: 7, wet: 4 }, // m/s²; full braking
  stopBeforeM: 20,
};

/** How far a rider without a warning sees the car, assumed from the light alone. */
export const sightFor = (lux) => (lux < 10 ? 40 : lux < 1000 ? 80 : 200);

/** Rides at one speed until brakeAtM before the car, then brakes evenly. */
function ride(speedKmh, brakeAtM, deceleration) {
  const v = speedKmh / 3.6, needsM = (v * v) / (2 * deceleration);
  const hits = needsM > brakeAtM;
  const atCar = !hits ? 0 : brakeAtM <= 0 ? v : Math.sqrt(v * v - 2 * deceleration * brakeAtM);
  const straightS = (START_M - Math.max(brakeAtM, 0)) / v;
  return { v, speedKmh, brakeAtM, deceleration, straightS,
    leftM: hits ? 0 : brakeAtM - needsM, hitKmh: atCar * 3.6,
    endS: straightS + (brakeAtM > 0 ? (v - atCar) / deceleration : 0) };
}

export function compare({ speedKmh, sightM, wet }) {
  const v = speedKmh / 3.6, { reactionS, gentle, hard, stopBeforeM } = ASSUMED;
  return {
    warned: ride(speedKmh, stopBeforeM + (v * v) / (2 * gentle), gentle),
    alone: ride(speedKmh, sightM - v * reactionS, wet ? hard.wet : hard.dry),
  };
}

/** Where a rider is and how fast, some seconds after the start. */
export function moment(of, seconds) {
  if (seconds >= of.endS) return { leftM: of.leftM, kmh: of.hitKmh, braking: false, over: true };
  const s = Math.max(0, seconds - of.straightS);
  if (s === 0) return { leftM: START_M - of.v * seconds, kmh: of.speedKmh, braking: false, over: false };
  return { leftM: of.brakeAtM - of.v * s + (of.deceleration * s * s) / 2,
    kmh: (of.v - of.deceleration * s) * 3.6, braking: true, over: false };
}
