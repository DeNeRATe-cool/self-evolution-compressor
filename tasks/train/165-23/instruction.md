I need assistance with two VBA macros for Sheet1 in Excel. The first macro, named delrow1, should delete rows where the cell in column C contains "#N/A". The second macro, named delrow2, should delete rows where the cell in column C does not contain "#N/A". I've attempted to write these macros, but both are returning errors. Additionally, after receiving advice to use the IsError function or smarter methods like filter or Range.SpecialCells, I created two more macros, delrow3 and delrow4, which also failed to work correctly. At one point, I tried replacing .Value with .Text in the If codeline as suggested, which seemed to resolve the issue. However, I'm unsure if it is the most efficient solution. I have limited knowledge of macro coding, and my attempts are attached in a file for review.

You are given spreadsheet file(s) at:
- /task/files/1_165-23_input.xlsx
- /task/files/2_165-23_input.xlsx
- /task/files/3_165-23_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_165-23_output.xlsx
- /task/files/2_165-23_output.xlsx
- /task/files/3_165-23_output.xlsx

Instruction type: Sheet-Level Manipulation
Answer position: 'Sheet1'!A2:N73
