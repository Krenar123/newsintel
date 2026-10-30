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
