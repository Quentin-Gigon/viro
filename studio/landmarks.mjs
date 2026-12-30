// Course cues for the illustrated scenery. Distances follow the bundled profiles.
// The summit and turnaround stay tied to the original end and turning point.
// back: the way back of a one-way course, measured from its turn. Only the place where it started has a sign there.
export function landmarks(route, back = false) {
  const n = route.length;
  const cues = {
    zurich: [
      [38, 'Zürich', 'Bürkliplatz'],
      [1230, 'Seefeld', 'Zürichsee'],
      [2580, 'Zürichhorn', 'Seeufer'],
      [3970, 'Zollikon', 'Goldküste'],
      [6427.7, 'Küsnacht', 'Wendepunkt'],
      [8950, 'Zollikon', 'Richtung Zürich'],
      [10970, 'Zürich', 'Seefeld'],
      [n - 43, 'Bürkliplatz', 'Ziel'],
    ],
    buchenegg: [
      [38, 'Adliswil', 'Waldistrasse'],
      [802, 'Buchenegg', 'Passstrasse'],
      [n - 2000, '2 km', 'bis zur Passhöhe'],
      [n - 1000, '1 km', 'bis zur Passhöhe'],
      [n - 36, 'Buchenegg', 'Passhöhe'],
    ],
    alpine: [
      [38, 'Realp', 'Furkastrasse'],
      [n - 10000, '10 km', 'bis zur Passhöhe'],
      [n - 8000, '8 km', 'Furkapass'],
      [n - 6000, '6 km', 'Furkapass'],
      [n - 4000, '4 km', 'Furkapass'],
      [n - 2000, '2 km', 'Furkapass'],
      [n - 1000, '1 km', 'bis zur Passhöhe'],
      [n - 36, 'Furkapass', 'Passhöhe'],
    ],
    aurora: [
      [38, 'Aurora', 'Valley loop'],
      [2500, 'Glass Lake', 'Northern shore'],
      [5000, 'Polar Night', 'Halfway'],
      [7500, 'Moonrise', 'Pine ridge'],
      [n - 36, 'Aurora', 'Valley loop'],
    ],
  };
  const signs = cues[route.id] || [];
  return (back ? signs.slice(0, 1).map(([meters, ...words]) => [n - meters, ...words]) : signs)
    .filter(([meters]) => meters >= 0 && meters < n)
    .map(([meters, name, caption]) => ({ meters, name, caption }));
}
