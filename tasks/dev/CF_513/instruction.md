I am trying to prepare a bill calendar that has bills on their due dates. I want to set up conditional formatting so that when an item occurring on a day is before today's current date (overdue) it is highlighted in red. Assuming that the date today is in J3.I tried so many things to try to get it to work - the only one I could get to work was using this:
=AND(B4<>"", INDEX($B$3:$B$38, ROUNDDOWN((ROW(B4)-ROW($B$3))/7, 0)*7+1) < TODAY())

Applied to just the blank cells/rows below my days:
=$B$4:$H$9,$B$11:$H$16,$B$18:$H$23,$B$25:$H$30,$B$32:$H$37,$B$39:$H$44

It works. however for some reason the third week on the calendar puts all items as overdue even though only the first one (3/10) should be overdue.

You are given spreadsheet file(s) at:
- /task/files/1_CF_513_input.xlsx
- /task/files/2_CF_513_input.xlsx
- /task/files/3_CF_513_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_CF_513_output.xlsx
- /task/files/2_CF_513_output.xlsx
- /task/files/3_CF_513_output.xlsx

Instruction type: Sheet-Level Manipulation
Answer position: 'Sheet1'!B1:H44
