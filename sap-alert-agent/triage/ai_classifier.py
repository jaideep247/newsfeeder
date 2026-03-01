# triage/ai_classifier.py
import openai
import json
import logging
from typing import Dict

from triage.rule_engine import TriageResult, Priority, AlertCategory

logger = logging.getLogger(__name__)


class AIClassifier:
    """
    Only called for low-confidence rule results (<0.6).
    Saves API costs — ~150 emails/day instead of 1,000.
    Uses GPT-4o-mini for speed + cost efficiency.
    """

    SYSTEM_PROMPT = """You are an SAP Production Support expert.
Analyze the email and return ONLY a JSON response with:
{
  "priority": "CRITICAL|HIGH|MEDIUM|LOW|SKIP",
  "category": "System Down|Batch Job Failure|IDoc Error|Missing Acknowledgement|Database Error|Financial Error|Performance|Transport|Security|Informational",
  "action_required": "specific SAP transaction and action to take",
  "sla_breach_risk": true|false,
  "reason": "one-line explanation",
  "key_details": {
    "system_id": "3-char SID if found",
    "error_type": "specific error",
    "affected_process": "business process affected"
  }
}

CRITICAL = needs action NOW (system down, payment failed, IDoc errors, missing acknowledgements)
HIGH = action within 30 minutes
MEDIUM = review within 2 hours
LOW = end of day
SKIP = informational / success notifications"""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini"):
        self.client = openai.OpenAI(api_key=api_key)
        self.model  = model

    def classify(self, email: Dict, rule_result: TriageResult) -> TriageResult:
        """Enhance low-confidence rule results with AI."""
        if rule_result.confidence >= 0.7:
            return rule_result  # Trust the rule engine

        prompt = (
            f"Subject: {email['subject']}\n"
            f"From: {email['sender']}\n\n"
            f"Email Body (first 2000 chars):\n{email['body'][:2000]}\n\n"
            f"Rule engine initial guess: {rule_result.priority} / {rule_result.category}\n"
            f"Matched keywords: {rule_result.matched_rules}\n\n"
            "Provide your expert SAP triage assessment."
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user",   "content": prompt},
                ],
                max_tokens=400,
                temperature=0.1,
                response_format={"type": "json_object"},
            )

            result = json.loads(response.choices[0].message.content)

            rule_result.priority        = Priority(result.get("priority", rule_result.priority))
            rule_result.category        = result.get("category", rule_result.category)
            rule_result.action_required = result.get("action_required", rule_result.action_required)
            rule_result.sla_breach_risk = result.get("sla_breach_risk", False)
            rule_result.confidence      = 0.88
            rule_result.extracted_info.update(result.get("key_details", {}))

            logger.debug(
                f"AI classifier result: {rule_result.priority} / {rule_result.category}"
            )

        except openai.OpenAIError as e:
            logger.warning(f"OpenAI API error during classification: {e}")
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.warning(f"Failed to parse AI classifier response: {e}")

        return rule_result
