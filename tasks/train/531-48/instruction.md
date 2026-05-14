I wrote an Excel VBA macro that was supposed to filter the data by three criteria, but when I tried to run the code, I ran into the "compile error: Named parameter not found" problem. The code aims to apply automatic filtering to ranges based on the eighth field, using three criteria: '=Sales Input STD', '=Sales Output STD', and '=Sales Clearing*'. The problem, however, arises in adapting to the third condition. At first, I neglected to provide a sample file for further context, but then I appended a file called "Filter by 3 criteria.xlsx". I realized the limitations when using wildcards after forum experts pointed out that the AutoFilter method allowed only two conditions by default and suggested using advanced filters or arrays. Then delete the unfiltered data.

You are given spreadsheet file(s) at:
- /task/files/1_531-48_input.xlsx
- /task/files/2_531-48_input.xlsx
- /task/files/3_531-48_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_531-48_output.xlsx
- /task/files/2_531-48_output.xlsx
- /task/files/3_531-48_output.xlsx

Instruction type: Sheet-Level Manipulation
Answer position: A1:T30
