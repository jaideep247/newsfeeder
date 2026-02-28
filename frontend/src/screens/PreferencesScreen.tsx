import React, { useState } from "react";
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  SafeAreaView,
  Switch,
  Alert,
} from "react-native";
import { updatePreferences } from "../services/api";

const ALL_TOPICS = [
  "Technology", "Business", "Politics", "Science",
  "Sports", "Culture", "Health", "Environment",
];

const ALL_SOURCES = [
  "BBC", "Reuters", "TechCrunch", "NYT",
  "The Guardian", "Wired", "AP News", "Bloomberg",
];

interface Props {
  initialTopics?: string[];
  initialSources?: string[];
  initialNovelty?: number;
}

export default function PreferencesScreen({
  initialTopics = [],
  initialSources = [],
  initialNovelty = 0.2,
}: Props) {
  const [topics, setTopics] = useState<string[]>(initialTopics);
  const [sources, setSources] = useState<string[]>(initialSources);
  const [novelty, setNovelty] = useState(initialNovelty > 0.5);
  const [saving, setSaving] = useState(false);

  function toggleTopic(t: string) {
    setTopics((prev) =>
      prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]
    );
  }

  function toggleSource(s: string) {
    setSources((prev) =>
      prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]
    );
  }

  async function save() {
    setSaving(true);
    try {
      await updatePreferences({
        topics,
        sources,
        novelty_weight: novelty ? 0.8 : 0.2,
        bias_slider: 0.5,
      });
      Alert.alert("Saved", "Your preferences have been updated.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <SafeAreaView style={styles.safe}>
      <ScrollView contentContainerStyle={styles.container}>
        <Text style={styles.heading}>Topics</Text>
        <View style={styles.chips}>
          {ALL_TOPICS.map((t) => (
            <TouchableOpacity
              key={t}
              style={[styles.chip, topics.includes(t) && styles.chipOn]}
              onPress={() => toggleTopic(t)}
            >
              <Text style={[styles.chipText, topics.includes(t) && styles.chipTextOn]}>
                {t}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        <Text style={styles.heading}>Sources</Text>
        <View style={styles.chips}>
          {ALL_SOURCES.map((s) => (
            <TouchableOpacity
              key={s}
              style={[styles.chip, sources.includes(s) && styles.chipOn]}
              onPress={() => toggleSource(s)}
            >
              <Text style={[styles.chipText, sources.includes(s) && styles.chipTextOn]}>
                {s}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        <View style={styles.row}>
          <View style={{ flex: 1 }}>
            <Text style={styles.heading}>Discovery Mode</Text>
            <Text style={styles.sub}>Show more topics outside your bubble</Text>
          </View>
          <Switch
            value={novelty}
            onValueChange={setNovelty}
            trackColor={{ false: "#334155", true: "#3b82f6" }}
            thumbColor="#fff"
          />
        </View>

        <TouchableOpacity
          style={[styles.saveBtn, saving && styles.saveBtnDisabled]}
          onPress={save}
          disabled={saving}
        >
          <Text style={styles.saveBtnText}>{saving ? "Saving…" : "Save Preferences"}</Text>
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:         { flex: 1, backgroundColor: "#0f172a" },
  container:    { padding: 20, paddingBottom: 40 },
  heading:      { color: "#f1f5f9", fontSize: 16, fontWeight: "700", marginTop: 24, marginBottom: 12 },
  sub:          { color: "#64748b", fontSize: 13 },
  chips:        { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  chip:         { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 20,
                  borderWidth: 1, borderColor: "#334155", backgroundColor: "#1e293b" },
  chipOn:       { backgroundColor: "#3b82f6", borderColor: "#3b82f6" },
  chipText:     { color: "#94a3b8", fontSize: 13 },
  chipTextOn:   { color: "#fff", fontWeight: "600" },
  row:          { flexDirection: "row", alignItems: "center", marginTop: 24 },
  saveBtn:      { marginTop: 36, backgroundColor: "#3b82f6", padding: 16,
                  borderRadius: 12, alignItems: "center" },
  saveBtnDisabled: { backgroundColor: "#1e3a5f" },
  saveBtnText:  { color: "#fff", fontSize: 16, fontWeight: "700" },
});
