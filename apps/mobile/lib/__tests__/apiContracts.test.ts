/** Mobile's API contract stays separate from device-only message state. */
import * as ts from "typescript";

declare const __dirname: string;

const ROOT = ts.sys.resolvePath(`${__dirname}/../..`);
const CONTRACTS = `${ROOT}/lib/api/contracts.ts`;
const PUBLIC = `${ROOT}/lib/api/types.ts`;
const PLAN = `${ROOT}/lib/plan.ts`;
const SOURCES = `${ROOT}/lib/searchSources.ts`;
const parsed = ts.getParsedCommandLineOfConfigFile(`${ROOT}/tsconfig.json`, {}, {
  ...ts.sys,
  onUnRecoverableConfigFileDiagnostic: () => undefined,
});
const program = ts.createProgram([CONTRACTS, PUBLIC, PLAN, SOURCES], { ...parsed?.options, noEmit: true });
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

describe("mobile API contracts", () => {
  it("the public types and helpers consume the same response declarations", () => {
    for (const name of ["AuthResult", "Chat", "ChatList", "SearchSource", "User"]) {
      expect(exported(PUBLIC, name)).toBe(exported(CONTRACTS, name));
    }
    for (const name of ["PlanId", "PlanFeature"]) {
      expect(exported(PLAN, name)).toBe(exported(CONTRACTS, name));
    }
    expect(exported(SOURCES, "SearchSource")).toBe(exported(CONTRACTS, "SearchSource"));
    expect(ts.getPreEmitDiagnostics(program).map((entry) => ts.flattenDiagnosticMessageText(entry.messageText, "\n")))
      .toEqual([]);
  });

  it("users accept only the current Free and Pro plans", () => {
    const plan = checker.getPropertyOfType(shape(PUBLIC, "User"), "plan");
    if (!plan) throw new Error("User has no plan");
    const type = checker.getTypeOfSymbol(plan);
    const values = type.isUnion() ? type.types.map((member) => member.isStringLiteral() ? member.value : null) : [];
    expect(values.sort()).toEqual(["free", "pro"]);
  });

  it("the displayed message extends the response without leaking device state into it", () => {
    const response = shape(CONTRACTS, "Message");
    for (const property of checker.getPropertiesOfType(response)) {
      expect(checker.getPropertyOfType(shape(PUBLIC, "Message"), property.name)).toBe(property);
    }
    for (const name of ["renderKey", "local_image_uri", "generationStopped", "replyNotSaved"]) {
      expect(checker.getPropertyOfType(shape(PUBLIC, "Message"), name)).toBeDefined();
      expect(checker.getPropertyOfType(response, name)).toBeUndefined();
    }
  });

  it("response contracts contain only exported types and no runtime dependencies", () => {
    const source = program.getSourceFile(CONTRACTS);
    if (!source) throw new Error("API contracts did not resolve");
    expect(source.statements.length).toBeGreaterThan(0);
    expect(source.statements.every((node) =>
      ts.isTypeAliasDeclaration(node) && node.modifiers?.some((modifier) => modifier.kind === ts.SyntaxKind.ExportKeyword),
    )).toBe(true);
  });
});
