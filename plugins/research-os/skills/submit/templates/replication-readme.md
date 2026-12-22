# Data and Code Availability Statement

## Overview

[Brief description of the replication package]

## Data Availability

| Data Source | Access | Location | Notes |
|-------------|--------|----------|-------|
| [Source] | [Public/Restricted] | [URL/path] | [How to obtain] |

## AI-Generated Data

[Delete this section if no model produced data used in the analysis. AI help with writing code is disclosed in the AI-use statement, not here.]

| Output | Model ID and date | Prompts | Parameters | Raw output | Post-processing | Checked by |
|--------|-------------------|---------|------------|------------|-----------------|------------|
| [variable or file] | [exact model ID, date run] | [file with the exact prompts] | [temperature, seed] | [path] | [script] | [who, sample size, agreement] |

## Computational Requirements

- **Software:** R [version] / Python [version]
- **Packages:** [list with versions]
- **Hardware:** [approximate runtime, memory requirements]
- **OS:** [tested on]

## Description of Programs

| Script | Input | Output | Description |
|--------|-------|--------|-------------|
| `01_clean.R` | `02_data/raw/` | `02_data/cleaned/` | Data cleaning |
| `02_analysis.R` | `02_data/cleaned/` | `04_paper/academic_paper/tables/` | Main analysis |

## Instructions for Replication

1. Install required packages: `[command]`
2. Place raw data in `02_data/raw/` (see Data Availability above)
3. Run scripts in numerical order: `[command]`
4. Output appears in `04_paper/academic_paper/tables/` and `04_paper/academic_paper/figures/`

## References

[If using others' data, cite it here]
