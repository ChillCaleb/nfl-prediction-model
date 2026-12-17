import pandas as pd
import os
from Legacy_Files.Engine.constants import full_to_abbr

# Adjust base path to point one level above the Engine folder
BASE_PATH = os.path.dirname(os.path.dirname(__file__))

# -------------------------------
# Load league-wide full schedule
# -------------------------------
_schedule_df = None

# Read and cache the existing league schedule.
def get_schedule_df():
    global _schedule_df
    if _schedule_df is None:
        path = os.path.join(BASE_PATH, "NFL", "raw_data", "Full_Schedule.csv")
        _schedule_df = pd.read_csv(path)
    return _schedule_df

# ============================
# League-Wide Team-Level Stats Loaders
# ============================

# Build abbreviation to full name mapping
abbr_to_full = {abbr: full for full, abbr in full_to_abbr.items()}

# --- Raw Data Loaders ---

# Return every schedule row that names a given team.
def get_team_row_from_schedule(df, team_input):
    print(f"🔎 Looking for team: '{team_input}' in schedule...")

    if not isinstance(team_input, str) or team_input.strip().lower() == "nan":
        raise ValueError("❌ Invalid team_input: input is missing or malformed.")

    team_name = team_input.strip().upper()

    df_normalized = df.copy()
    df_normalized["Winner/tie"] = df["Winner/tie"].astype(str).str.strip().str.upper()
    df_normalized["Loser/tie"]  = df["Loser/tie"].astype(str).str.strip().str.upper()

    match = df_normalized[
        (df_normalized["Winner/tie"] == team_name) |
        (df_normalized["Loser/tie"] == team_name)
    ]

    if match.empty:
        raise ValueError(f"❌ Team '{team_input}' not found in schedule.")

    print(f"✅ Match found for team: '{team_input}'")
    return match

# Find the first matching team row in a stats table.
def get_team_row(df, team_input, column=None):
    from Engine.constants import abbr_to_full

    if team_input in abbr_to_full:
        team_name = abbr_to_full[team_input]
    else:
        team_name = team_input

    if column is None:
        for possible in ["Tm", "Team"]:
            if possible in df.columns:
                column = possible
                break

    if column is None:
        raise ValueError("❌ No valid team-identifying column found in dataframe.")

    row = df[df[column].astype(str).str.strip().str.upper() == str(team_name).strip().upper()]
    if row.empty:
        raise ValueError(f"❌ Team '{team_input}' not found in column '{column}'")

    return row.iloc[0]

# ============================
#  Offense
# ============================

# Load the league's team offense totals.
def get_team_total_offense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_team_total_offense.csv")
    return pd.read_csv(file_path)

# Load team situational offense stats.
def get_team_situational_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_team_situational.csv")
    return pd.read_csv(file_path)

# Load team offensive drive stats.
def get_team_drive_stats_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_team_drive_stats.csv")
    return pd.read_csv(file_path)

# Load team rushing offense stats.
def get_rushing_offense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_rushing_offense.csv")
    return pd.read_csv(file_path)

# Load team passing offense stats.
def get_passing_offense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_passing_offense.csv")
    return pd.read_csv(file_path)

# Load offense totals for legacy callers.
def get_total_offense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_team_total_offense.csv")
    return pd.read_csv(file_path)

# ============================
# Defense
# ============================

# Load the league's team defense totals.
def get_total_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "Total_Defense.csv")
    return pd.read_csv(file_path)

# Load team situational defense stats.
def get_situational_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_situational_defense.csv")
    return pd.read_csv(file_path)

# Load team defensive drive stats.
def get_drive_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_drive_defense.csv")
    return pd.read_csv(file_path)

# Load team rushing defense stats.
def get_rushing_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_rushing_defense.csv")
    return pd.read_csv(file_path)

# Load team passing defense stats.
def get_passing_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_passing_defense.csv")
    return pd.read_csv(file_path)

# Load team scoring defense stats.
def get_scoring_defense_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "cleaned_scoring_defense.csv")
    return pd.read_csv(file_path)

# ============================
#  Special Teams
# ============================

# Load league special-teams stats.
def get_special_teams_df():
    file_path = os.path.join(BASE_PATH, "NFL", "raw_data", "Total_Special_Teams.csv")
    return pd.read_csv(file_path)

# ============================
#  League-Wide
# ============================

# Read the legacy box score CSV for one team.
def get_team_boxscore_df(team_abbr):
    file_name = f"24_{team_abbr.lower()}_BS.csv"
    folder_path = os.path.join(BASE_PATH, team_abbr)
    full_path = os.path.join(folder_path, file_name)
    return pd.read_csv(full_path)

# --- Team Rating Cache Interface ---

_dfs = {}

# Return the cached team frame or an empty frame.
def get_df(abbr):
    return _dfs.get(abbr, pd.DataFrame())

# Store a frame in the team cache.
def set_df(abbr, df):
    _dfs[abbr] = df

# Assign supplied values as columns in a team's cached frame.
def update_df(abbr, **cols):
    df = get_df(abbr).copy()
    for col, val in cols.items():
        df[col] = [val]
    set_df(abbr, df)
