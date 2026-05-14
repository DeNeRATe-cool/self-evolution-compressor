I need to amend my code to extract account numbers from the 'Acc Numbers' sheet to the 'Extract Acc Non Zero' sheet, specifically only copying those account numbers whose corresponding values in Column B are not zero. My current macro clears the 'Extract Acc Non Zero' sheet, copies the entire range of account numbers from the 'Acc Numbers' sheet starting at A2 to the last row, and pastes the values in the 'Extract Acc Non Zero' sheet starting at cell A1. However, it does not filter out the account numbers where the value in Column B is zero, which is a capability I require.

You are given spreadsheet file(s) at:
- /task/files/1_470-22_input.xlsx
- /task/files/2_470-22_input.xlsx
- /task/files/3_470-22_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_470-22_output.xlsx
- /task/files/2_470-22_output.xlsx
- /task/files/3_470-22_output.xlsx

Instruction type: Sheet-Level Manipulation
Answer position: 'Extract Acc Non Zero'!A1:B28
