import React, {useEffect, useState} from "react";
import {
  KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView,
  StatusBar, StyleSheet, Text, TextInput, View,
} from "react-native";

const hostedDemo = Platform.OS === "web" && process.env.EXPO_PUBLIC_HOSTED_DEMO === "1";

const reviewActions = {open: "Reopen", later: "Review later", done: "Mark reviewed"};

export default function App() {
  const [address, setAddress] = useState(process.env.EXPO_PUBLIC_API_URL || "");
  const [token, setToken] = useState("");
  const [workspace, setWorkspace] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [selected, setSelected] = useState("");

  async function request(path, options = {}) {
    if (hostedDemo) return globalThis.publicDemoRequest(path, options);
    const url = new URL(address.trim());
    if (!["https:", "http:"].includes(url.protocol)) throw new Error("Enter an HTTP or HTTPS server URL.");
    const headers = {"Content-Type": "application/json"};
    if (token.trim()) headers.Authorization = "Bearer " + token.trim();
    const response = await fetch(url.origin + "/api" + path, {...options, headers});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    return data;
  }

  async function load(update) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (update) await update();
      setWorkspace(await request("/workspace"));
    } catch (failure) {
      setError(failure.message || "Could not connect. Check the server address and Wi-Fi.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (hostedDemo) load();
  }, []);

  useEffect(() => {
    if (!workspace?.active || busy) return;
    const timer = setTimeout(() => load(), 2000);
    return () => clearTimeout(timer);
  }, [workspace, busy]);

  const batch = workspace?.submission;
  const batchJobs = batch?.jobs || [];
  const submitted = batchJobs.filter(job => job.status === "Submitted").length;
  const updates = workspace?.activity || [];
  const applications = workspace?.applications || [];
  const attention = applications.filter(row => row.needsReview);
  const rows = showAll ? applications : attention;
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <StatusBar barStyle="dark-content" />
      <ScrollView contentContainerStyle={[styles.content, hostedDemo && styles.hostedContent]} keyboardShouldPersistTaps="handled"
        refreshControl={<RefreshControl refreshing={busy} onRefresh={() => load()} />}>
        <Text style={styles.brand}>JobSearch Studio</Text>
        <Text style={styles.title}>{workspace || hostedDemo ? "Application inbox" : "Connect to workspace"}</Text>
        {error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}
        {!workspace ? (
          hostedDemo ? (
            <Button label={busy ? "Loading…" : "Reload demo"} disabled={busy} onPress={() => load()} />
          ) : (
          <View style={styles.card}>
            <Text style={styles.label}>Server URL</Text>
            <TextInput style={styles.input} value={address} onChangeText={setAddress} autoCapitalize="none"
              keyboardType="url" autoCorrect={false} placeholder="http://192.168.1.10:8765" accessibilityLabel="Server URL" />
            <Text style={styles.label}>Access token, if required</Text>
            <TextInput style={styles.input} value={token} onChangeText={setToken} secureTextEntry
              autoCapitalize="none" accessibilityLabel="Access token" />
            <Button label={busy ? "Connecting…" : "Connect"} disabled={busy || !address.trim()} onPress={() => load()} />
          </View>
          )
        ) : (
          <>
            <Text style={styles.quiet}>{workspace.mode === "demo" ? "Demo workspace" : "Local JobSearch"}</Text>
            <View style={styles.actions}>
              <Button label={showAll ? `Needs review (${attention.length})` : `All applications (${applications.length})`}
                onPress={() => setShowAll(!showAll)} />
              {hostedDemo
                ? <Button label="Refresh" disabled={busy} onPress={() => load()} />
                : <Button label="Disconnect" disabled={busy} onPress={() => {setWorkspace(null); setToken(""); setSelected("");}} />}
            </View>
            {batch ? (
              <View style={styles.card}>
                <Text style={styles.role}>Latest application batch</Text>
                <Text style={styles.quiet}>{submitted} submitted · {batchJobs.length} selected</Text>
                {(batch.status === "failed" || batch.status === "interrupted") && batch.detail
                  ? <Text style={styles.error}>Batch interrupted. Check the results below.</Text> : null}
                {batchJobs.map(job => (
                  <Text key={job.id} style={styles.quiet}>
                    {job.company} · {job.status}{job.excel ? " · " + job.excel : ""}
                  </Text>
                ))}
              </View>
            ) : null}
            <View style={styles.card}>
              <Text style={styles.role}>Inbox updates</Text>
              {workspace.lastInboxSync ? (
                <Text style={styles.quiet}>{workspace.inboxPreview ? "Last preview " : "Last synced "}{new Date(workspace.lastInboxSync).toLocaleString("en-US", {
                  timeZone: "America/New_York", month: "short", day: "numeric",
                  hour: "numeric", minute: "2-digit", timeZoneName: "short",
                })}</Text>
              ) : null}
              {updates.length ? updates.map((item, index) => (
                <View key={item.date + "-" + index}>
                  <Text style={styles.status}>{[item.kind, item.company].filter(Boolean).join(" · ")}</Text>
                  {[item.role, item.date.slice(0, 10)].some(Boolean)
                    ? <Text style={styles.quiet}>{[item.role, item.date.slice(0, 10)].filter(Boolean).join(" · ")}</Text>
                    : null}
                </View>
              )) : <Text style={styles.quiet}>No recent inbox updates.</Text>}
            </View>
            {rows.length === 0 ? <Text style={styles.quiet}>No applications in this view.</Text> : null}
            {rows.map(row => (
              <View key={row.id} style={styles.card}>
                <Pressable accessibilityRole="button" accessibilityState={{expanded: selected === row.id}}
                  onPress={() => setSelected(selected === row.id ? "" : row.id)}>
                  <Text style={styles.status}>{row.status} · {row.review === "open" ? "Open" : row.review === "later" ? "Later" : "Reviewed"}</Text>
                  <Text style={styles.role}>{row.role}</Text>
                  <Text style={styles.quiet}>{row.company}</Text>
                </Pressable>
                {selected === row.id ? (
                  <>
                    <View style={styles.actions}>
                      {Object.entries(reviewActions).filter(([state]) => state !== row.review).map(([state, label]) => (
                        <Button key={state} label={label} disabled={busy}
                          onPress={() => load(() => request("/applications/" + encodeURIComponent(row.id), {
                            method: "PATCH", body: JSON.stringify({review: state}),
                          }))} />
                      ))}
                    </View>
                  </>
                ) : null}
              </View>
            ))}
          </>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

function Button({label, onPress, disabled}) {
  return (
    <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress}
      style={[styles.button, disabled && styles.disabled]}>
      <Text style={styles.buttonText}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: {flex: 1, backgroundColor: "#f1f4fa"},
  content: {paddingTop: Platform.OS === "android" ? (StatusBar.currentHeight || 24) + 24 : 66,
    paddingHorizontal: 20, paddingBottom: 32, gap: 13},
  hostedContent: {width: "100%", maxWidth: 650, alignSelf: "center", paddingTop: 28},
  brand: {fontSize: 15, fontWeight: "700", color: "#343ab2"},
  title: {fontSize: 30, fontWeight: "800", color: "#162138"},
  card: {padding: 15, backgroundColor: "#fff", borderWidth: 1, borderColor: "#dce3ef", borderRadius: 13, gap: 10},
  status: {color: "#343ab2", fontWeight: "700", fontSize: 14},
  role: {fontSize: 19, fontWeight: "700", color: "#162138", marginVertical: 3},
  quiet: {fontSize: 15, color: "#536079"},
  label: {fontSize: 15, fontWeight: "600", color: "#162138"},
  input: {minHeight: 46, borderWidth: 1, borderColor: "#bfc9dc", borderRadius: 8, padding: 10, fontSize: 16, color: "#162138"},
  actions: {flexDirection: "row", flexWrap: "wrap", gap: 8},
  button: {minHeight: 44, justifyContent: "center", paddingHorizontal: 12, paddingVertical: 8,
    borderRadius: 8, backgroundColor: "#343ab2"},
  disabled: {opacity: 0.55},
  buttonText: {color: "#fff", fontSize: 15, fontWeight: "650"},
  error: {fontSize: 15, color: "#8d2528"},
});
