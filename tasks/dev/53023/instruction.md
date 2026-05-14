How do I modify my XLOOKUP function in Excel to work with wildcard characters when I'm trying to reference two separate cells against a single cell in the reference table so that it correctly returns the associated cost? Currently, I have the days of the week and names of individuals in separate cells, but in my reference table, these are combined within the same cell. My goal is to get the cost for 'Tuesday' and 'Person 3' which are in separate cells in my workbook (B11 and C11, respectively) but are in the same cell in the reference table. The unsuccessful formula I used is '=XLOOKUP(B11,I4:I8,XLOOKUP(C11,I4:I8,K4:K8,,2))', and even incorporating '*' did not solve the issue.

You are given spreadsheet file(s) at:
- /task/files/1_53023_input.xlsx
- /task/files/2_53023_input.xlsx
- /task/files/3_53023_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_53023_output.xlsx
- /task/files/2_53023_output.xlsx
- /task/files/3_53023_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: F11
