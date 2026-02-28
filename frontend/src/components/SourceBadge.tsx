import React from "react";
import { View, Text, StyleSheet } from "react-native";

interface Props {
  name: string;
  credibility: number; // 0.0 – 1.0
}

export function SourceBadge({ name, credibility }: Props) {
  const color =
    credibility >= 0.8 ? "#22c55e" : credibility >= 0.5 ? "#f59e0b" : "#ef4444";
  const label =
    credibility >= 0.8 ? "Trusted" : credibility >= 0.5 ? "Mixed" : "Unverified";

  return (
    <View style={styles.row}>
      <View style={[styles.dot, { backgroundColor: color }]} />
      <Text style={styles.source}>{name}</Text>
      <View style={[styles.badge, { borderColor: color }]}>
        <Text style={[styles.badgeText, { color }]}>{label}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row:       { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 4 },
  dot:       { width: 6, height: 6, borderRadius: 3 },
  source:    { color: "#94a3b8", fontSize: 12, fontWeight: "600" },
  badge:     { borderWidth: 1, borderRadius: 8, paddingHorizontal: 6, paddingVertical: 2 },
  badgeText: { fontSize: 10, fontWeight: "700" },
});
