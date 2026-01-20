# config.py

import os

def find_root_dir(marker='.git'):
    current_dir = os.path.abspath(os.path.dirname(__file__))
    while True:
        if marker in os.listdir(current_dir) or current_dir == os.path.dirname(current_dir):
            return current_dir
        current_dir = os.path.dirname(current_dir)

PROJECT_ROOT = find_root_dir()

# Spreadsheet configuration
FILE_PATH = os.path.join(PROJECT_ROOT, '260106 New Parts Price ® 관리 호환박스정리 1107 a-q.xlsx')
SHEET_NAME = 'ELBP'
HEADER_ROW_INDEX = 5
DATA_START_ROW = 7
TARGET_BORDER_COLUMNS_LETTERS = ['B', 'C', 'D', 'E', 'J', 'K']
PN_HEADER = 'PART NO.'

# Processing flags
INCOMPATIBLE_FLAG = 'itsOwnGroup'
MAX_ROWS_FOR_TESTING = 0 # A number or 0 (for processing all)

# LLM processor for parts expansion
LLM_MAX_ROWS_FOR_TESTING = 0