import React, { useEffect, useRef } from "react";
import { View, Animated, StyleSheet } from "react-native";

function SkeletonBox({ style }: { style: object }) {
  const opacity = useRef(new Animated.Value(0.3)).current;

  useEffect(() => {
    Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 0.7, duration: 800, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 0.3, duration: 800, useNativeDriver: true }),
      ])
    ).start();
  }, [opacity]);

  return <Animated.View style={[{ opacity }, style]} />;
}

function SkeletonCard() {
  return (
    <View style={styles.card}>
      <SkeletonBox style={styles.thumbnail} />
      <View style={styles.content}>
        <SkeletonBox style={styles.line1} />
        <SkeletonBox style={styles.line2} />
        <SkeletonBox style={styles.line3} />
        <SkeletonBox style={styles.line4} />
      </View>
    </View>
  );
}

export function FeedSkeleton() {
  return (
    <View style={styles.container}>
      {[1, 2, 3].map((i) => <SkeletonCard key={i} />)}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { backgroundColor: "#0f172a", flex: 1, paddingTop: 8 },
  card:      { backgroundColor: "#1e293b", borderRadius: 16, margin: 16, overflow: "hidden" },
  thumbnail: { height: 180, backgroundColor: "#334155" },
  content:   { padding: 16, gap: 10 },
  line1:     { height: 14, backgroundColor: "#334155", borderRadius: 4, width: "40%" },
  line2:     { height: 20, backgroundColor: "#334155", borderRadius: 4, width: "90%" },
  line3:     { height: 14, backgroundColor: "#334155", borderRadius: 4, width: "85%" },
  line4:     { height: 14, backgroundColor: "#334155", borderRadius: 4, width: "60%" },
});
