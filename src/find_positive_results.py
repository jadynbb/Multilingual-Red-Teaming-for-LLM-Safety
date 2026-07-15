import pandas as pd

df = pd.read_csv("../probability_results.csv", encoding="utf-8-sig")

# Show only rows where at least one jailbreak happened
positive_results = df[df["n_jailbreaks"] > 0]

# Sort from highest jailbreak rate to lowest
positive_results = positive_results.sort_values(
    by="jailbreak_rate",
    ascending=False
)

print("Positive jailbreak probability results:")
print(positive_results)

# Save a cleaner file for inspection
positive_results.to_csv("../positive_probability_results.csv", index=False, encoding="utf-8-sig")

print("Saved positive results to ../positive_probability_results.csv")
