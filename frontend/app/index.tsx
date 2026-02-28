import React, { useState, useEffect } from "react";
import AsyncStorage from "@react-native-async-storage/async-storage";
import OnboardingScreen from "../src/screens/OnboardingScreen";
import FeedScreen from "../src/screens/FeedScreen";
import { Article } from "../src/services/api";

export default function RootLayout() {
  const [onboarded, setOnboarded] = useState<boolean | null>(null);

  useEffect(() => {
    AsyncStorage.getItem("onboarding_complete").then((val) => {
      setOnboarded(val === "true");
    });
  }, []);

  if (onboarded === null) return null; // splash hold

  if (!onboarded) {
    return (
      <OnboardingScreen
        onComplete={async () => {
          await AsyncStorage.setItem("onboarding_complete", "true");
          setOnboarded(true);
        }}
      />
    );
  }

  return (
    <FeedScreen
      onOpenArticle={(article: Article) => {
        // TODO: push to article detail screen
        console.log("Open article:", article.article_id);
      }}
    />
  );
}
