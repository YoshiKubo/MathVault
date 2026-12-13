import Lean

namespace MathVaultCore

open Lean

/-- Records `(disproofDeclName, targetDeclName)` pairs declared via `@[mv_disproof Target]`. -/
initialize mvDisproofExt : SimplePersistentEnvExtension (Name × Name) (Std.HashMap Name Name) ←
  registerSimplePersistentEnvExtension {
    name := `MathVaultCore.mvDisproofExt
    addImportedFn := fun entries =>
      entries.foldl (init := {}) fun acc arr =>
        arr.foldl (init := acc) fun m (disproof, target) => m.insert disproof target
    addEntryFn := fun m (disproof, target) => m.insert disproof target
  }

/-- Attribute `@[mv_disproof Target.Name]` linking a disproof theorem to its target proposition. -/
initialize registerBuiltinAttribute {
  name := `mv_disproof
  descr := "Mark a theorem as a disproof of a target Vault proposition (proving ¬ Target)."
  add := fun decl stx kind => do
    if kind != AttributeKind.global then
      throwError "@[mv_disproof] must be global"
    let env ← getEnv
    if !env.contains decl then
      throwError "Declaration {decl} not found"
    let targetStx ← match stx with
      | `(attr| mv_disproof $target:ident) => pure target
      | _ => throwError "Usage: @[mv_disproof Target.Proposition.Name]"
    let targetName ← Lean.Elab.realizeGlobalConstNoOverloadWithInfo targetStx
    setEnv (mvDisproofExt.addEntry env (decl, targetName))
}

end MathVaultCore
