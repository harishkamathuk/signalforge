import { z } from 'zod';

// Configure before constructing any route schemas. A side-effect-only import
// is discarded by this app's production build.
function validation() {
  z.config({ jitless: true });
  return z;
}
export const schema = validation();
