#!/usr/bin/env python3
"""
================================================================================
Deprecated alias for data_preprocessing.py
Project: 5G O-RAN Digital Twin MLOps Pipeline
================================================================================
This file used to be a byte-for-byte copy of data_preprocessing.py. The two
copies drifted apart with every edit, so the logic now lives in one place only.

Use data_preprocessing.py directly:
    python3 data_preprocessing.py

This wrapper stays behind so existing commands and docs keep working.
================================================================================
"""

from data_preprocessing import run_standalone_preprocessing

if __name__ == '__main__':
    print("NOTE: export_cleaned_data.py is deprecated; "
          "run data_preprocessing.py instead.")
    run_standalone_preprocessing()
