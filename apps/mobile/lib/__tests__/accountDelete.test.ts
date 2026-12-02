import { accountDeleteFailureKey, isAccountDeleteComplete } from "@/lib/auth/accountDelete";

describe("isAccountDeleteComplete", () => {
  it("treats the server's account_deleted as the account already gone", () => {
    expect(isAccountDeleteComplete({ status: 401, code: "account_deleted" })).toBe(true);
  });

  it("never reads any other 401 or a 404 as deleted: the account may still be there", () => {
    // A session ended on another phone, a token expired with its refresh.
    expect(isAccountDeleteComplete({ status: 401, code: null })).toBe(false);
    expect(isAccountDeleteComplete({ status: 401 })).toBe(false);
    expect(isAccountDeleteComplete({ status: 404, code: "not_found" })).toBe(false);
  });

  it("does not treat a failed wipe as done", () => {
    expect(isAccountDeleteComplete({ status: 500 })).toBe(false);
    expect(isAccountDeleteComplete(new Error("network"))).toBe(false);
  });
});

describe("accountDeleteFailureKey", () => {
  it("says Recall is unavailable, to try again, when the API could not serve the delete", () => {
    expect(accountDeleteFailureKey("unavailable")).toBe("common.service_unavailable");
  });

  it("says the delete failed otherwise", () => {
    expect(accountDeleteFailureKey("failed")).toBe("settings.delete_failed");
  });
});
