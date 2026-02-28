import React, { useRef } from "react";
import {
  Animated,
  PanResponder,
  View,
  Text,
  StyleSheet,
  Dimensions,
  TouchableOpacity,
} from "react-native";
import { Image } from "expo-image";
import { SourceBadge } from "./SourceBadge";
import { logInteraction, Article } from "../services/api";

const { width: SCREEN_W } = Dimensions.get("window");
const SWIPE_THRESHOLD = SCREEN_W * 0.35;
const SWIPE_OUT_DURATION = 200;

interface Props {
  article: Article;
  onSwipeLeft: () => void;
  onSwipeRight: () => void;
  onPress: () => void;
  sessionId: string;
}

export function SwipeableCard({
  article,
  onSwipeLeft,
  onSwipeRight,
  onPress,
  sessionId,
}: Props) {
  const position = useRef(new Animated.ValueXY()).current;
  const readStart = useRef(Date.now());

  const rotate = position.x.interpolate({
    inputRange: [-SCREEN_W / 2, 0, SCREEN_W / 2],
    outputRange: ["-10deg", "0deg", "10deg"],
    extrapolate: "clamp",
  });

  const likeOpacity = position.x.interpolate({
    inputRange: [0, SCREEN_W / 4],
    outputRange: [0, 1],
    extrapolate: "clamp",
  });

  const nopeOpacity = position.x.interpolate({
    inputRange: [-SCREEN_W / 4, 0],
    outputRange: [1, 0],
    extrapolate: "clamp",
  });

  function swipeOut(direction: "left" | "right") {
    const x = direction === "right" ? SCREEN_W + 100 : -SCREEN_W - 100;
    Animated.timing(position, {
      toValue: { x, y: 0 },
      duration: SWIPE_OUT_DURATION,
      useNativeDriver: true,
    }).start(() => {
      const dwell = Math.round((Date.now() - readStart.current) / 1000);
      logInteraction({
        article_id: article.article_id,
        action: direction === "right" ? "like" : "dislike",
        dwell_time: dwell,
        session_id: sessionId,
      });
      direction === "right" ? onSwipeRight() : onSwipeLeft();
      position.setValue({ x: 0, y: 0 });
    });
  }

  const panResponder = PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderMove: Animated.event(
      [null, { dx: position.x, dy: position.y }],
      { useNativeDriver: false }
    ),
    onPanResponderRelease: (_, { dx }) => {
      if (dx > SWIPE_THRESHOLD) swipeOut("right");
      else if (dx < -SWIPE_THRESHOLD) swipeOut("left");
      else
        Animated.spring(position, {
          toValue: { x: 0, y: 0 },
          useNativeDriver: true,
        }).start();
    },
  });

  return (
    <Animated.View
      style={[
        styles.card,
        {
          transform: [
            { translateX: position.x },
            { translateY: position.y },
            { rotate },
          ],
        },
      ]}
      {...panResponder.panHandlers}
    >
      {/* Like overlay */}
      <Animated.View
        style={[styles.overlay, styles.likeOverlay, { opacity: likeOpacity }]}
      >
        <Text style={[styles.overlayText, { color: "#22c55e" }]}>LIKE</Text>
      </Animated.View>

      {/* Nope overlay */}
      <Animated.View
        style={[styles.overlay, styles.nopeOverlay, { opacity: nopeOpacity }]}
      >
        <Text style={[styles.overlayText, { color: "#ef4444" }]}>SKIP</Text>
      </Animated.View>

      <TouchableOpacity activeOpacity={0.9} onPress={onPress}>
        {article.thumbnail_url ? (
          <Image
            source={{ uri: article.thumbnail_url }}
            style={styles.thumbnail}
            placeholder={article.blur_hash}
            contentFit="cover"
            transition={200}
            cachePolicy="memory-disk"
          />
        ) : (
          <View style={styles.thumbnailPlaceholder} />
        )}

        <View style={styles.content}>
          <SourceBadge
            name={article.source.name}
            credibility={article.source.credibility_score}
          />
          <Text style={styles.title} numberOfLines={3}>
            {article.title}
          </Text>
          <Text style={styles.summary} numberOfLines={3}>
            {article.summary}
          </Text>
          <View style={styles.topicRow}>
            {article.topics.slice(0, 3).map((t) => (
              <View key={t} style={styles.topicChip}>
                <Text style={styles.topicText}>{t}</Text>
              </View>
            ))}
          </View>
        </View>
      </TouchableOpacity>

      {/* Action buttons */}
      <View style={styles.actions}>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => swipeOut("left")}
        >
          <Text style={styles.actionSkip}>✕  Skip</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.actionBtn, styles.actionLikeBtn]}
          onPress={() => swipeOut("right")}
        >
          <Text style={styles.actionLike}>♥  Like</Text>
        </TouchableOpacity>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: "#1e293b",
    borderRadius: 16,
    margin: 16,
    shadowColor: "#000",
    shadowOpacity: 0.3,
    shadowRadius: 10,
    elevation: 8,
  },
  overlay: {
    position: "absolute",
    top: 20,
    zIndex: 10,
    padding: 8,
    borderRadius: 8,
    borderWidth: 3,
  },
  likeOverlay: { left: 20, borderColor: "#22c55e" },
  nopeOverlay: { right: 20, borderColor: "#ef4444" },
  overlayText: { fontSize: 20, fontWeight: "900", letterSpacing: 2 },
  thumbnail: { width: "100%", height: 180, borderTopLeftRadius: 16, borderTopRightRadius: 16 },
  thumbnailPlaceholder: {
    width: "100%",
    height: 100,
    backgroundColor: "#334155",
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
  },
  content: { padding: 16 },
  title: { color: "#f1f5f9", fontSize: 18, fontWeight: "700", marginVertical: 8, lineHeight: 24 },
  summary: { color: "#94a3b8", fontSize: 14, lineHeight: 20 },
  topicRow: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 12 },
  topicChip: {
    backgroundColor: "#0f172a",
    borderRadius: 12,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  topicText: { color: "#64748b", fontSize: 11 },
  actions: {
    flexDirection: "row",
    justifyContent: "space-around",
    padding: 16,
    borderTopWidth: 1,
    borderTopColor: "#0f172a",
  },
  actionBtn: {
    flex: 1,
    alignItems: "center",
    padding: 12,
    borderRadius: 8,
    marginHorizontal: 4,
    backgroundColor: "#0f172a",
  },
  actionLikeBtn: { backgroundColor: "#14532d" },
  actionSkip: { color: "#ef4444", fontWeight: "600" },
  actionLike: { color: "#22c55e", fontWeight: "600" },
});
