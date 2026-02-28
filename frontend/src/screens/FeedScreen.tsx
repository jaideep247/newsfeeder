import React, { useCallback, useRef } from "react";
import {
  FlatList,
  RefreshControl,
  ActivityIndicator,
  StyleSheet,
  SafeAreaView,
  Text,
  View,
} from "react-native";
import { SwipeableCard } from "../components/SwipeableCard";
import { FeedSkeleton } from "../components/FeedSkeleton";
import { useFeed } from "../hooks/useFeed";
import { logInteraction, Article } from "../services/api";
// @ts-ignore – react-native-uuid types
import uuid from "react-native-uuid";

const SESSION_ID: string = uuid.v4() as string;

interface Props {
  onOpenArticle: (article: Article) => void;
}

export default function FeedScreen({ onOpenArticle }: Props) {
  const { articles, loading, refreshing, hasMore, fetchMore, refresh } =
    useFeed();
  const viewedRef = useRef<Set<string>>(new Set());

  const handleViewable = useCallback(({ viewableItems }: any) => {
    viewableItems.forEach(({ item }: { item: Article }) => {
      if (!viewedRef.current.has(item.article_id)) {
        viewedRef.current.add(item.article_id);
        logInteraction({
          article_id: item.article_id,
          action: "read",
          dwell_time: 0,
          session_id: SESSION_ID,
        });
      }
    });
  }, []);

  if (loading && articles.length === 0) {
    return <FeedSkeleton />;
  }

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.header}>
        <Text style={styles.headerTitle}>For You</Text>
      </View>
      <FlatList
        data={articles}
        keyExtractor={(item) => item.article_id}
        renderItem={({ item }) => (
          <SwipeableCard
            article={item}
            sessionId={SESSION_ID}
            onSwipeLeft={() => {}}
            onSwipeRight={() => {}}
            onPress={() => onOpenArticle(item)}
          />
        )}
        onEndReached={hasMore ? fetchMore : undefined}
        onEndReachedThreshold={0.3}
        onViewableItemsChanged={handleViewable}
        viewabilityConfig={{
          itemVisiblePercentThreshold: 60,
          minimumViewTime: 3000,
        }}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={refresh}
            tintColor="#3b82f6"
          />
        }
        ListFooterComponent={
          hasMore ? (
            <ActivityIndicator color="#3b82f6" style={{ margin: 16 }} />
          ) : null
        }
        style={styles.list}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:        { flex: 1, backgroundColor: "#0f172a" },
  header:      { paddingHorizontal: 20, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: "#1e293b" },
  headerTitle: { color: "#f1f5f9", fontSize: 22, fontWeight: "800" },
  list:        { flex: 1 },
});
