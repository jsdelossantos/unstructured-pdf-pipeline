# Campus Facility PDF Data Extraction Pipeline

## Overview
This repository contains the backend data extraction engine built for a broader campus facility architecture project. The core problem this script solves is the ingestion of highly unstructured, inconsistently formatted PDF records (such as room schedules and inventory lists) provided by different administrative departments. 

This pipeline automates the extraction, cleaning, and transformation of that raw PDF data into a unified, queryable JSON schema, eliminating manual data entry bottlenecks.

## Technical Stack
* **Language:** Python 3.x
* **Extraction & Parsing:** `pdfplumber`
* **Data Structuring:** JSON, Python Dictionaries/Hash Maps

## Pipeline Architecture
1. **Extraction (E):** Ingests raw, multi-format administrative PDF files using `pdfplumber` to accurately map table structures and text blocks.
2. **Transformation (T):** Cleans and normalizes the extracted text, handling edge cases such as merged cells, missing headers, and varying departmental formats.
3. **Load (L):** Exports the sanitized data into a standardized JSON payload, which acts as the primary data source for the system's offline SQLite database.

*(Note: The repository contains only the extraction logic. The full application repository and raw administrative data remain private to comply with university data policies).*
