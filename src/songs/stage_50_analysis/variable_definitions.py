"""What each measure of the validation exercises is, how the project builds it, and how to read it.

`DEFINITIONS` maps a panel column to two texts: what the variable is and how the project
builds the value of a country, and how to read its values. `COUNTRY_ONLY_YEARS` gives the
years of a measure that has one value per country. The validation figures put these texts
in the table of variables before each scatter and in the notes.
"""

# How the project turns the answers of the Integrated Values Surveys into one country value.
IVS_BUILD = "Weighted mean of each survey year, then the mean over the survey years."
BARRO_BUILD = "Mean of the World Values Survey, ISSP and Gallup surveys of 1981 to 2000."
WINDOW_MEAN = "Mean over the years of the window."
HOFSTEDE_BUILD = "From IBM employee surveys and later replications."

DEFINITIONS: dict[str, tuple[str, str]] = {
    "ivs_religion_important": (
        "Answer to “How important is religion in your life?” (question A006), turned "
        f"so that 1 is not at all important and 4 is very important. {IVS_BUILD}",
        "1 to 4; higher: religion is more important",
    ),
    "ivs_god_important": (
        "Answer to “How important is God in your life?” (question F063), from 1 (not "
        f"at all important) to 10 (very important). {IVS_BUILD}",
        "1 to 10; higher: God is more important",
    ),
    "ivs_attend_services": (
        "How often the person attends religious services (question F028), turned so that 1 is "
        f"never and 8 is more than once a week. {IVS_BUILD}",
        "1 to 8; higher: more frequent attendance",
    ),
    "ivs_religious_person": (
        "Share of people who say that they are a religious person, against not a religious "
        f"person or a convinced atheist (question F034). {IVS_BUILD}",
        "share, 0 to 1; higher: more religious people",
    ),
    "ivs_trust_people": (
        "Share of people who say that most people can be trusted, against “you need to be "
        f"very careful” (question A165). {IVS_BUILD}",
        "share, 0 to 1; higher: more trust",
    ),
    "ivs_trust_neighborhood": (
        "Trust in the people of the neighborhood (question G007_18_B), turned so that 1 is no "
        f"trust at all and 4 is complete trust. {IVS_BUILD}",
        "1 to 4; higher: more trust",
    ),
    "ivs_trust_family": (
        "Trust in the family (question D001_B), turned so that 1 is no trust at all and 4 is "
        f"complete trust. {IVS_BUILD}",
        "1 to 4; higher: more trust",
    ),
    "ivs_env_over_growth": (
        "Share of people who say that protecting the environment should have priority, even if "
        f"it slows economic growth (question B008). {IVS_BUILD}",
        "share, 0 to 1; higher: more concern for the environment",
    ),
    "ivs_env_give_income": (
        "Agreement with “I would give part of my income if I were certain that the money "
        "would be used to prevent environmental pollution” (question B001), turned so that "
        f"1 is strongly disagree and 4 is strongly agree. {IVS_BUILD}",
        "1 to 4; higher: more willing to pay",
    ),
    "ivs_env_pay_taxes": (
        "Agreement with “I would agree to an increase in taxes if the extra money were used "
        "to prevent environmental pollution” (question B002), turned so that 1 is strongly "
        f"disagree and 4 is strongly agree. {IVS_BUILD}",
        "1 to 4; higher: more willing to pay",
    ),
    "bm_attend_monthly": (
        "Share of adults who attend religious services at least once a month (item CHMO of "
        f"the file of Barro and McCleary). {BARRO_BUILD}",
        "share, 0 to 1; higher: more attendance",
    ),
    "bm_believe_god": (
        "Share of adults who believe in God (item GOD of the file of Barro and McCleary). "
        f"{BARRO_BUILD}",
        "share, 0 to 1; higher: more belief",
    ),
    "gallup_connected": (
        "Percent of people who feel very or fairly connected to other people (Meta-Gallup, "
        "Global State of Social Connections, survey of 2022 and 2023). One value per country.",
        "percent; higher: more connected, less lonely",
    ),
    "gallup_not_connected": (
        "Percent of people who feel not at all connected to other people (Meta-Gallup, Global "
        "State of Social Connections, survey of 2022 and 2023). One value per country.",
        "percent; higher: more isolated",
    ),
    "alcohol_litres_per_capita": (
        "Total alcohol consumption, recorded and unrecorded, in litres of pure alcohol per "
        f"person aged 15 and over in a year (WHO, indicator EE6F72A). {WINDOW_MEAN}",
        "litres per person per year; higher: more drinking",
    ),
    "cannabis_use_prevalence": (
        "Percent of the population that used cannabis in the past year, best estimate of a "
        "national survey (UNODC, World Drug Report 2024). For a country and year the project "
        f"keeps one survey, ages 15 to 64 first. {WINDOW_MEAN}",
        "percent of people; higher: more use",
    ),
    "drug_use_death_rate": (
        "Deaths from drug use disorders per 100,000 people, all ages (WHO Global Health "
        f"Estimates 2021). {WINDOW_MEAN}",
        "deaths per 100,000 people; higher: more deaths",
    ),
    "whr_negative_affect": (
        "Mean share of people who felt worry, sadness and anger for much of the previous day "
        f"(Gallup World Poll, World Happiness Report 2024). {WINDOW_MEAN}",
        "share, 0 to 1; higher: more negative feelings",
    ),
    "whr_positive_affect": (
        "Mean share of people who laughed, felt enjoyment and did or learned something "
        "interesting on the previous day (Gallup World Poll, World Happiness Report 2024). "
        f"{WINDOW_MEAN}",
        "share, 0 to 1; higher: more positive feelings",
    ),
    "whr_life_evaluation": (
        "Mean answer to the Cantril ladder: on a ladder from 0 (the worst possible life) to 10 "
        "(the best possible life), where do you stand now? (Gallup World Poll, World Happiness "
        f"Report 2026; each year is a 3-year average). {WINDOW_MEAN}",
        "0 to 10; higher: a better life",
    ),
    "divorce_rate_per_1000": (
        "Divorces per 1,000 people: the divorces of a country and year in the UN Demographic "
        "Yearbook, divided by the population of the UN World Population Prospects. "
        f"{WINDOW_MEAN}",
        "divorces per 1,000 people; higher: more divorce",
    ),
    "marriage_rate_per_1000": (
        "Marriages per 1,000 people, the crude marriage rate (OECD Family Database, through "
        f"Our World in Data); mostly OECD countries. {WINDOW_MEAN}",
        "marriages per 1,000 people; higher: more marriage",
    ),
    "singulate_mean_age_at_marriage_women": (
        "Singulate mean age at marriage of women: the mean age at first marriage of the women "
        "who marry before age 50, from censuses and surveys (UN World Marriage Data 2019). "
        f"{WINDOW_MEAN}",
        "years; higher: later marriage",
    ),
    "currently_married_women_25_29": (
        "Percent of women aged 25 to 29 who are married now, from censuses and surveys (UN "
        f"World Marriage Data 2019). {WINDOW_MEAN}",
        "percent of women aged 25 to 29; higher: more marriage",
    ),
    "hofstede_pdi": (
        "Power distance: how far the less powerful members of a society accept that power is "
        f"distributed unequally. {HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more acceptance of hierarchy",
    ),
    "hofstede_idv": (
        "Individualism: a preference for a loose society in which people look after "
        "themselves and their close family, against a society of tight groups. "
        f"{HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more individualist",
    ),
    "hofstede_mas": (
        "Masculinity: a preference for achievement, assertiveness and material reward, "
        f"against cooperation, modesty and quality of life. {HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more masculine",
    ),
    "hofstede_uai": (
        "Uncertainty avoidance: how uncomfortable the members of a society are with "
        f"uncertainty and ambiguity. {HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more avoidance",
    ),
    "hofstede_lto": (
        "Long-term orientation, World Values Survey version: a preference for thrift and for "
        f"preparing for the future, against keeping traditions. {HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more long-term",
    ),
    "hofstede_ivr": (
        "Indulgence: a society that allows people to enjoy life and have fun, against a "
        f"society that controls these desires with strict norms. {HOFSTEDE_BUILD}",
        "index, 0 to 100; higher: more indulgent",
    ),
}

# The years of a measure with one value per country, for the table of variables.
COUNTRY_ONLY_YEARS = {
    **dict.fromkeys(
        (
            "hofstede_pdi",
            "hofstede_idv",
            "hofstede_mas",
            "hofstede_uai",
            "hofstede_lto",
            "hofstede_ivr",
        ),
        "one value (2015 file)",
    ),
    "bm_attend_monthly": "surveys of 1981 to 2000",
    "bm_believe_god": "surveys of 1981 to 2000",
    "gallup_connected": "2022 and 2023",
    "gallup_not_connected": "2022 and 2023",
}
