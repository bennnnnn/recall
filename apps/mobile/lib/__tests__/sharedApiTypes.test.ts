/** Both clients consume one API contract; device-only message state stays on mobile. */
import * as ts from "typescript";

declare const __dirname: string;

const ROOT = ts.sys.resolvePath(`${__dirname}/../..`);
const SHARED = ts.sys.resolvePath(`${ROOT}/../../packages/api-types/index.ts`);
const MOBILE = `${ROOT}/lib/api/types.ts`;
const WEB = ts.sys.resolvePath(`${ROOT}/../web/src/api/types.ts`);
const parsed = ts.getParsedCommandLineOfConfigFile(`${ROOT}/tsconfig.json`, {}, {
  ...ts.sys,
  onUnRecoverableConfigFileDiagnostic: () => undefined,
});
const program = ts.createProgram([SHARED, MOBILE, WEB], { ...parsed?.options, noEmit: true });
const checker = program.getTypeChecker();

function exported(file: string, name: string): ts.Symbol {
  const source = program.getSourceFile(file);
  const module = source && checker.getSymbolAtLocation(source);
  const symbol = module && checker.getExportsOfModule(module).find((entry) => entry.name === name);
  if (!symbol) throw new Error(`${file} does not export ${name}`);
  return symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
}

function shape(file: string, name: string): ts.Type {
  return checker.getDeclaredTypeOfSymbol(exported(file, name));
}

describe("shared API types", () => {
  it("both clients re-export the same declarations instead of copying response types", () => {
    for (const name of ["AuthResult", "Chat", "ChatList", "SearchSource", "User"]) {
      expect(exported(MOBILE, name)).toBe(exported(SHARED, name));
      expect(exported(WEB, name)).toBe(exported(SHARED, name));
    }
    expect(ts.getPreEmitDiagnostics(program).map((entry) => ts.flattenDiagnosticMessageText(entry.messageText, "\n")))
      .toEqual([]);
  });

  it("both users accept only the current Free and Pro plans", () => {
    for (const file of [MOBILE, WEB]) {
      const plan = checker.getPropertyOfType(shape(file, "User"), "plan");
      if (!plan) throw new Error("User has no plan");
      const type = checker.getTypeOfSymbol(plan);
      const values = type.isUnion() ? type.types.map((member) => member.isStringLiteral() ? member.value : null) : [];
      expect(values.sort()).toEqual(["free", "pro"]);
    }
  });

  it("mobile extends the wire message without leaking device state into the shared contract", () => {
    const wire = shape(SHARED, "Message");
    for (const property of checker.getPropertiesOfType(wire)) {
      expect(checker.getPropertyOfType(shape(MOBILE, "Message"), property.name)).toBe(property);
      expect(checker.getPropertyOfType(shape(WEB, "Message"), property.name)).toBe(property);
    }
    for (const name of ["renderKey", "local_image_uri", "generationStopped", "replyNotSaved"]) {
      expect(checker.getPropertyOfType(shape(MOBILE, "Message"), name)).toBeDefined();
      expect(checker.getPropertyOfType(wire, name)).toBeUndefined();
      expect(checker.getPropertyOfType(shape(WEB, "Message"), name)).toBeUndefined();
    }
  });

  it("the shared module contains only exported types and no runtime dependencies", () => {
    const source = program.getSourceFile(SHARED);
    if (!source) throw new Error("Shared API types did not resolve");
    expect(source.statements.length).toBeGreaterThan(0);
    expect(source.statements.every((node) =>
      ts.isTypeAliasDeclaration(node) && node.modifiers?.some((modifier) => modifier.kind === ts.SyntaxKind.ExportKeyword),
    )).toBe(true);
  });
});
