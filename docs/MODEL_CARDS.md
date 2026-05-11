# Model Cards

## PoissonGoalModel

Status: local MVP implementation.

Purpose:

- Estimate expected goals for each team.
- Convert expected goals into scoreline probabilities.
- Produce `1X2`, `Over/Under 2.5`, and `BTTS` probabilities.

Known limitations:

- Assumes independent goal counts.
- Needs Dixon-Coles or another correction for low-score/draw behavior.
- Sparse teams use shrunk/default rates.

## EloEngine

Status: local MVP implementation.

Purpose:

- Maintain dynamic team ratings.
- Convert rating difference into a 1X2 probability baseline.

Known limitations:

- Draw handling is approximate.
- Home advantage and K-factor need validation on real data.

## DixonColesGoalModel

Status: lightweight local MVP implementation.

Purpose:

- Apply low-score correction to Poisson scorelines.

Known limitations:

- This is not yet a full fitted Dixon-Coles likelihood model.
- Promotion requires walk-forward proof versus Poisson.

## MLOutcomeModel

Status: local MVP implementation.

Purpose:

- Produce 1X2 probabilities from tabular pre-match-safe features.
- Build features from prior team history, not the target match final score.
- Use sklearn logistic regression when enough data exists.
- Fall back to league-frequency probabilities for tiny datasets.

Promotion rule:

- May enter production ensemble only if walk-forward tests show stable out-of-sample improvement and acceptable calibration.

Known limitations:

- Real production use needs more seasons, calibration, and feature-version persistence.

## EnsembleModel

Status: local MVP implementation.

Purpose:

- Blend Poisson, Elo, and ML outcome probabilities.
- Report model disagreement for uncertainty handling.

Known limitations:

- Current weights are fixed.
- Learned weights require a larger validation history.

## ShotXGModel

Status: local MVP implementation.

Purpose:

- Convert StatsBomb-style shot events into expected-goals probabilities.
- Use logistic regression when enough labeled shots are available.
- Use a transparent distance/angle/body-part fallback for tiny local samples.

Known limitations:

- The fallback is not a professional fitted xG model.
- Production promotion needs a larger StatsBomb Open Data training pull, calibration checks, and attribution review.
