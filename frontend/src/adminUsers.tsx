/** Accounts: who can sign in, as what, and on whose behalf.
 *
 *  A client-role user is attached to one client record, and that
 *  attachment is what every permission check downstream reads, so getting
 *  it right here matters more than the size of the screen suggests.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { UserInput } from "./api";
import { Panel, Pill } from "./ui";

export function AdminUsers() {
  const queryClient = useQueryClient();
  const [userForm, setUserForm] = useState<UserInput>({
    email: "",
    name: "",
    password: "",
    role: "client",
    client_id: null,
    is_active: true,
  });
  const [userSaveStatus, setUserSaveStatus] = useState("");
  const [verifyFor, setVerifyFor] = useState<number | null>(null);
  const [verifyNote, setVerifyNote] = useState("");
  const [verifyStatus, setVerifyStatus] = useState("");

  const users = useQuery({
    queryKey: ["users"],
    queryFn: api.users,
  });
  // The client list was fetched only while the Clients page was open, so on
  // the admin page the "attach to client" dropdown was empty unless you had
  // been to that page first and warmed the cache. Asking for it here fixes
  // that; the query key is shared, so it is still one request.
  const clients = useQuery({
    queryKey: ["clients"],
    queryFn: api.clients,
  });
  const userData = users.data ?? [];
  const clientData = clients.data ?? [];

  async function saveUser(event: React.FormEvent) {
    event.preventDefault();
    setUserSaveStatus("Saving...");
    try {
      await api.createUser({
        ...userForm,
        client_id: userForm.role === "client" ? userForm.client_id : null,
      });
      setUserSaveStatus("Saved");
      setUserForm({
        email: "",
        name: "",
        password: "",
        role: "client",
        client_id: null,
        is_active: true,
      });
      queryClient.invalidateQueries({ queryKey: ["users"] });
    } catch (error) {
      setUserSaveStatus(error instanceof Error ? error.message : "Save failed");
    }
  }

  async function setVerified(clientId: number, verified: boolean) {
    setVerifyStatus("Saving...");
    try {
      await api.setIdentityVerification(clientId, {
        verified,
        note: verified ? verifyNote : undefined,
      });
      setVerifyStatus(verified ? "Recorded" : "Withdrawn");
      setVerifyFor(null);
      setVerifyNote("");
      queryClient.invalidateQueries({ queryKey: ["clients"] });
    } catch (error) {
      setVerifyStatus(error instanceof Error ? error.message : "Could not save");
    }
  }

  return (
    <>
              <Panel eyebrow="Access" title="Create User">
                <form className="admin-form" onSubmit={saveUser}>
                  <div className="form-grid">
                    <label>
                      Name
                      <input
                        value={userForm.name}
                        onChange={(event) => setUserForm({ ...userForm, name: event.target.value })}
                        placeholder="Full name"
                        required
                      />
                    </label>
                    <label>
                      Email
                      <input
                        value={userForm.email}
                        onChange={(event) => setUserForm({ ...userForm, email: event.target.value })}
                        placeholder="user@example.com"
                        required
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      Role
                      <select
                        value={userForm.role}
                        onChange={(event) => setUserForm({ ...userForm, role: event.target.value })}
                      >
                        <option value="client">Client</option>
                        <option value="analyst">Analyst</option>
                        <option value="admin">Admin</option>
                      </select>
                    </label>
                    <label>
                      Client
                      <select
                        value={userForm.client_id || ""}
                        onChange={(event) => setUserForm({ ...userForm, client_id: event.target.value ? Number(event.target.value) : null })}
                        disabled={userForm.role !== "client"}
                      >
                        <option value="">No client</option>
                        {clientData.map((client) => (
                          <option value={client.id} key={client.id}>{client.name}</option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <label>
                    Temporary password
                    <input
                      type="password"
                      value={userForm.password}
                      onChange={(event) => setUserForm({ ...userForm, password: event.target.value })}
                      placeholder="Set a temporary password"
                      required
                    />
                  </label>
                  <button className="primary-button" type="submit">Create User</button>
                  {userSaveStatus ? <p className="muted">{userSaveStatus}</p> : null}
                </form>
              </Panel>

              {/* Watching a public figure needs nobody's permission. Speaking
                  as one does. This is where that is recorded, and it is
                  deliberately a person reading a letter rather than a check
                  a form could pass. */}
              <Panel
                eyebrow="Access"
                title="Who may speak as themselves"
                action={
                  <Pill tone={clientData.every((client) => client.identity_verified) ? "green" : "gold"}>
                    {clientData.filter((client) => client.identity_verified).length} of {clientData.length} verified
                  </Pill>
                }
              >
                <p className="muted">
                  An unverified account can still watch, search and receive
                  briefs. It cannot generate a response draft or a press
                  briefing in its own name.
                </p>
                <div className="source-list">
                  {clientData.length ? (
                    clientData.map((client) => (
                      <article className="source-card" key={client.id}>
                        <div className="source-main">
                          <div>
                            <div className="card-meta">
                              <Pill tone={client.identity_verified ? "green" : "coral"}>
                                {client.identity_verified ? "verified" : "not verified"}
                              </Pill>
                              <Pill>{client.client_type}</Pill>
                            </div>
                            <strong>{client.name}</strong>
                            <p>
                              {client.identity_verified && client.identity_verified_at
                                ? `Recorded ${new Date(client.identity_verified_at).toLocaleDateString()}`
                                : "May not publish in this name"}
                            </p>
                          </div>
                          {client.identity_verified ? (
                            <button type="button" onClick={() => setVerified(client.id, false)}>
                              Withdraw
                            </button>
                          ) : verifyFor === client.id ? (
                            <form
                              className="admin-form"
                              onSubmit={(event) => {
                                event.preventDefault();
                                setVerified(client.id, true);
                              }}
                            >
                              <label>
                                How was it established?
                                <input
                                  value={verifyNote}
                                  onChange={(event) => setVerifyNote(event.target.value)}
                                  placeholder="Mail from the party domain, a phone call, a letter"
                                  required
                                />
                              </label>
                              <button className="primary-button" type="submit">Record</button>
                            </form>
                          ) : (
                            <button type="button" onClick={() => { setVerifyFor(client.id); setVerifyNote(""); }}>
                              Verify
                            </button>
                          )}
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No client accounts loaded.</div>
                  )}
                </div>
                {verifyStatus ? <p className="muted">{verifyStatus}</p> : null}
              </Panel>

              <Panel eyebrow="Access" title="Users" action={<Pill tone="gold">{userData.length} users</Pill>}>
                <div className="source-list">
                  {userData.length ? (
                    userData.map((user) => (
                      <article className="source-card" key={user.id}>
                        <div className="source-main">
                          <div>
                            <div className="card-meta">
                              <Pill tone={user.role === "admin" ? "coral" : user.role === "analyst" ? "gold" : "green"}>{user.role}</Pill>
                              <Pill>{user.is_active ? "active" : "inactive"}</Pill>
                              {user.client_id ? <Pill>client #{user.client_id}</Pill> : null}
                            </div>
                            <strong>{user.name}</strong>
                            <p>{user.email}</p>
                          </div>
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No users loaded.</div>
                  )}
                </div>
              </Panel>
    </>
  );
}
