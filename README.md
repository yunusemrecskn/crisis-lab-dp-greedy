<div align="center">

# 🚑 Crisis Lab — Dynamic Programming vs. Greedy

**Fictional disaster-logistics lab: knapsack-style procurement, repair scheduling and convoy routing with DP and greedy.**

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white) ![Matplotlib](https://img.shields.io/badge/Matplotlib-11557C?style=for-the-badge) ![Algorithm Analysis](https://img.shields.io/badge/Algorithm%20Analysis-8250df?style=for-the-badge) ![2026](https://img.shields.io/badge/2026-2ea44f?style=for-the-badge)

</div>

---

## 📖 Overview

Four experiments on a synthetic crisis-response scenario comparing exact **dynamic programming** with **greedy** heuristics: supply procurement (0/1 knapsack vs. greedy ratio), knapsack scaling, repair scheduling (weighted interval scheduling vs. earliest-finish greedy) and convoy ordering (FIFO / SPT / EDD, minimum crews). All data is fictional.

## ✨ Features

- DP and greedy solvers written with the standard library only
- Deterministic tie-breaking and seeded data — results reproduce exactly
- Unit tests run before the experiments (15/15 + bonus)
- CSV results, combined plot and an 8-page report

## 🚀 Getting Started

```bash
pip install matplotlib
python crisis_lab.py
```

## 📁 Project Structure

```text
crisis-lab-dp-greedy/
├── data/
│   ├── medium/
│   └── small/
├── results/
├── crisis_lab.py
└── report.pdf
```

## 🎓 Context

Project 3 — Algorithm Analysis, Fatih Sultan Mehmet Vakıf University, December 2026. Template provided by the course; TODO sections are my implementation.

---

<div align="center">

Made by **[Yunus Emre Coşkun](https://github.com/yunusemrecskn)** · Computer Engineering @ Fatih Sultan Mehmet Vakıf University

</div>
