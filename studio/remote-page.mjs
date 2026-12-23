// The page a phone opens after scanning the code in the Viro app. The key sits after the # in the
// address, so it is never part of a page request; every live request carries it in a header.
import { access } from './data.mjs';
import { openRemote } from './remote.mjs';

access.key = location.hash.slice(1);
openRemote({ alone: true });
// Scanning a new code in the same tab only changes the part after the #.
addEventListener('hashchange', () => (access.key = location.hash.slice(1)));
