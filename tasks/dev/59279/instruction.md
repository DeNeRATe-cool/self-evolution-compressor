How can I create a formula in Excel to extract a date of birth from a string, where the first six characters represent the date starting from right to left, with the first two characters being the year in two-digit format, the next two characters being the month, and the last two the day? For example, '840723008147' should result in '1984/7/23' and '200120305195' should result in '2020/1/20'. The formula should interpret the two-digit year and convert it into a four-digit year, considering dates as far back as 1930.

My current formula is:   MID(A1,5,2)&"/"&MID(A1,3,2)&"/"&LEFT(A1,2)&""

You are given spreadsheet file(s) at:
- /task/files/1_59279_input.xlsx
- /task/files/2_59279_input.xlsx
- /task/files/3_59279_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_59279_output.xlsx
- /task/files/2_59279_output.xlsx
- /task/files/3_59279_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: B1:B2
