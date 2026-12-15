// dsh-socratic-preset — configuration-only bundle.
//
// The behaviour is declared in cordis.patch.yml: it inserts the `socratic`
// agent preset (persona + compaction only) and pins it as the profile default,
// then disables the shipped coding presets. No runtime plugin is exported;
// this module exists so the package resolves and passes the same syntax check
// as the other socratic bundles.

export const name = "socratic-preset";

export function apply() {
  // Intentionally empty: the patch owns the composition.
}
