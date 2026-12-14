import Lean

namespace MathVaultCore

open Lean

/-- `@[mv_disproof Target]` で登録された `(反証定理名, 対象命題名)` の組を `.olean` 間に永続保存する環境拡張。 -/
initialize mvDisproofExt : SimplePersistentEnvExtension (Name × Name) (Std.HashMap Name Name) ←
  registerSimplePersistentEnvExtension {
    name := `MathVaultCore.mvDisproofExt
    -- 別モジュールから読み込まれたペア群を 1 つの HashMap に統合する
    addImportedFn := fun entries =>
      entries.foldl (init := {}) fun acc arr =>
        arr.foldl (init := acc) fun m (disproof, target) => m.insert disproof target
    addEntryFn := fun m (disproof, target) => m.insert disproof target
  }

/-- 反証定理を元の命題へ紐付ける属性 `@[mv_disproof Target.Name]`。
    実際の否定型（`¬ Target`）との一致検査は `mv-extract` 実行時に `Meta.isDefEq` で行う。 -/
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
