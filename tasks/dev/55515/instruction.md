In my Excel workbook, I have two tabs. On the first tab, named 'Main', I need to count specific occurrences of an ID, for example, the number 780 in column D, but only when there is a corresponding non-empty value (such as 'reviewer_does_not_have_product') in column H. I want the count to be displayed on a second tab, Sheet1, in a specific cell, G19. This count should reflect the number of times ID 780 appears in column D and has an associated final decision in column H of the 'Main' tab. My current formula is:COUNTIFS(Main!H:H,A2,Main!D:D,"<>")

You are given spreadsheet file(s) at:
- /task/files/1_55515_input.xlsx
- /task/files/2_55515_input.xlsx
- /task/files/3_55515_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_55515_output.xlsx
- /task/files/2_55515_output.xlsx
- /task/files/3_55515_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: 'Sheet1'!B2:M20
