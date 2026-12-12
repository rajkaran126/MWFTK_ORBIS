/** Shared camera-tracking state (God's Eye View "tracked entity"): set by clicking a satellite, cleared by Esc or
 *  "Stop tracking". `applied` is what the camera rig is currently doing. */
export const tracking = { on: false, applied: false, pin: false };

export function setTracking(on: boolean) {
  tracking.on = on;
  window.dispatchEvent(new CustomEvent("orbis:tracking", { detail: on }));
}
