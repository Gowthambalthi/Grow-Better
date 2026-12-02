import json
import os
import numpy as np
import pandas as pd
from datetime import datetime
import math

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996  # 95%
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return p_hat, lower, upper

def calculate_mean_ci(values, confidence=0.95):
    if len(values) == 0:
        return 0.0, 0.0, 0.0
    arr = np.array(values)
    mean = np.mean(arr)
    if len(arr) < 2:
        return mean, mean, mean
    std_err = np.std(arr, ddof=1) / math.sqrt(len(arr))
    z = 1.95996
    return mean, mean - z * std_err, mean + z * std_err

print("Statistical helper functions defined.")
