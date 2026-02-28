import React, { useState } from "react";
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  SafeAreaView,
} from "react-native";
import { updatePreferences } from "../services/api";

const TOPICS = [
  "Technology", "Business", "Politics",
  "Science", "Sports", "Culture", "Health", "Environment",
];
const SOURCES = [
  "BBC", "Reuters", "TechCrunch", "NYT",
  "The Guardian", "Wired", "AP News", "Bloomberg",
];

const BIAS_OPTIONS = [
  { label: "Keep me in my comfort zone", value: 0.1 },
  { label: "Balanced mix", value: 0.5 },
  { label: "Surprise me often", value: 0.9 },
];

const QUESTIONS = [
  {
    id: "topics",
    question: "Which topics interest you most?",
    subtitle: "Select all that apply",
    options: TOPICS,
    multi: true,
  },
  {
    id: "sources",
    question: "Preferred news sources?",
    subtitle: "Choose your trusted outlets",
    options: SOURCES,
    multi: true,
  },
  {
    id: "bias_slider",
    question: "How do you prefer your feed?",
    subtitle: "Adjust your content balance",
    options: BIAS_OPTIONS.map((o) => o.label),
    multi: false,
  },
];

interface Props {
  onComplete: () => void;
}

export default function OnboardingScreen({ onComplete }: Props) {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Record<string, any>>({
    topics: [],
    sources: [],
    bias_slider: 0.5,
  });
  const [saving, setSaving] = useState(false);

  const q = QUESTIONS[step];

  function toggleOption(option: string) {
    if (q.multi) {
      const arr: string[] = answers[q.id] ?? [];
      setAnswers({
        ...answers,
        [q.id]: arr.includes(option)
          ? arr.filter((o) => o !== option)
          : [...arr, option],
      });
    } else {
      const biasOpt = BIAS_OPTIONS.find((o) => o.label === option);
      setAnswers({ ...answers, [q.id]: biasOpt?.value ?? 0.5 });
    }
  }

  function isSelected(opt: string): boolean {
    const val = answers[q.id];
    if (Array.isArray(val)) return val.includes(opt);
    const biasOpt = BIAS_OPTIONS.find((o) => o.label === opt);
    return biasOpt ? biasOpt.value === val : false;
  }

  async function handleNext() {
    if (step < QUESTIONS.length - 1) {
      setStep(step + 1);
      return;
    }
    setSaving(true);
    try {
      await updatePreferences({
        topics: answers.topics ?? [],
        sources: answers.sources ?? [],
        novelty_weight: answers.bias_slider ?? 0.2,
        bias_slider: answers.bias_slider ?? 0.5,
      });
      onComplete();
    } finally {
      setSaving(false);
    }
  }

  const canProceed = q.multi
    ? (answers[q.id]?.length ?? 0) > 0
    : answers[q.id] !== undefined;

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.container}>
        {/* Progress bar */}
        <View style={styles.progressBar}>
          <View
            style={[
              styles.progressFill,
              { width: `${((step + 1) / QUESTIONS.length) * 100}%` },
            ]}
          />
        </View>
        <Text style={styles.stepLabel}>
          Step {step + 1} of {QUESTIONS.length}
        </Text>

        <Text style={styles.question}>{q.question}</Text>
        <Text style={styles.subtitle}>{q.subtitle}</Text>

        <ScrollView contentContainerStyle={styles.options} showsVerticalScrollIndicator={false}>
          {q.options.map((opt) => (
            <TouchableOpacity
              key={opt}
              style={[styles.chip, isSelected(opt) && styles.chipSelected]}
              onPress={() => toggleOption(opt)}
            >
              <Text
                style={[styles.chipText, isSelected(opt) && styles.chipTextSelected]}
              >
                {opt}
              </Text>
            </TouchableOpacity>
          ))}
        </ScrollView>

        <TouchableOpacity
          style={[styles.nextBtn, !canProceed && styles.nextBtnDisabled]}
          onPress={handleNext}
          disabled={!canProceed || saving}
        >
          <Text style={styles.nextBtnText}>
            {saving
              ? "Saving…"
              : step < QUESTIONS.length - 1
              ? "Next →"
              : "Build My Feed"}
          </Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:             { flex: 1, backgroundColor: "#0f172a" },
  container:        { flex: 1, padding: 24 },
  progressBar:      { height: 4, backgroundColor: "#1e293b", borderRadius: 2, marginBottom: 32 },
  progressFill:     { height: 4, backgroundColor: "#3b82f6", borderRadius: 2 },
  stepLabel:        { color: "#64748b", fontSize: 12, marginBottom: 8 },
  question:         { color: "#f1f5f9", fontSize: 26, fontWeight: "700", marginBottom: 8 },
  subtitle:         { color: "#94a3b8", fontSize: 14, marginBottom: 24 },
  options:          { flexDirection: "row", flexWrap: "wrap", gap: 10, paddingBottom: 16 },
  chip:             {
    paddingVertical: 10,
    paddingHorizontal: 16,
    borderRadius: 20,
    borderWidth: 1,
    borderColor: "#334155",
    backgroundColor: "#1e293b",
  },
  chipSelected:     { backgroundColor: "#3b82f6", borderColor: "#3b82f6" },
  chipText:         { color: "#94a3b8", fontSize: 14 },
  chipTextSelected: { color: "#fff", fontWeight: "600" },
  nextBtn:          {
    marginTop: "auto",
    backgroundColor: "#3b82f6",
    padding: 16,
    borderRadius: 12,
    alignItems: "center",
  },
  nextBtnDisabled:  { backgroundColor: "#1e3a5f" },
  nextBtnText:      { color: "#fff", fontSize: 16, fontWeight: "700" },
});
