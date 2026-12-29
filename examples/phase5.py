"""Offline demonstration. A fixed model supplies one wrong script and one correction."""

QUESTION = "Flag daily tickets above three times the preceding seven-day median. Export the checked table."
# This is sent as text to the sandbox. The host never imports or executes it.
SOURCE = """
import pandas as pd
table = pd.read_csv('/input/data0.csv').sort_values('date')
table['baseline'] = table['count'].shift(1).rolling(7).median()
table['threshold'] = 3 * table['baseline']
table['flag'] = (table['count'] > table['threshold']).astype('boolean')
table.loc[table['baseline'].isna(), 'flag'] = pd.NA
table.to_parquet('/work/result.parquet', index=False)
"""


class DemoModel:
    async def generate(self, instruction, context, schema):
        if "tools" in context:
            return {
                "objective": QUESTION,
                "steps": [
                    {
                        "id": "detect",
                        "tool": "run_python",
                        "inputs": ["data0"],
                        "args": {"task": "Find ticket spikes"},
                        "output": "daily",
                    },
                    {
                        "id": "export",
                        "tool": "export_excel",
                        "inputs": ["daily"],
                        "args": {},
                        "output": "book",
                    },
                ],
            }
        # Make the first attempt include Jan 8, then correct it on feedback.
        return {
            "source": SOURCE
            if context.get("previous_error") == "flag_mismatch"
            else SOURCE.replace(" > ", " >= ")
        }
