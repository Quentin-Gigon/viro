/**
 * Which courses ride through a landscape from survey data, and how it is opened. Every other course, and one whose
 * landscape does not load, gets the drawn scenery of scenery.mjs.
 */
const FIELDS = ['alpine', 'buchenegg', 'zurich'];
const SURVEYS = ['tremola', 'scheidegg', 'chasseral', 'leman', 'bielersee', 'lanzarote'];

export const surveyed = (route) => FIELDS.includes(route.id) || SURVEYS.includes(route.id);

/** options: the course as `profile`, 'low' or 'high' as `quality`, and the `view` of the first picture. Gives null for a course without survey data. */
export async function openLandscape(canvas, options) {
  const { id } = options.profile;
  if (FIELDS.includes(id)) return (await import('./field/landscape.mjs')).createField(canvas, options);
  if (SURVEYS.includes(id)) return (await import('./survey/view.mjs')).createSurvey(canvas, options);
  return null;
}
