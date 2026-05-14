I have a column with values formatted as 'What:Who-Size-SKU' (e.g., 'FG:BJ-155-00310'), and I need to extract the 'Size' component to convert it into a corresponding gallon size (e.g., '155' to '15.5 gals'). What formula can I use to filter and display this information? I've tried using VLOOKUP without consistent success. Additionally, can you explain the syntax of the formula '=LOOKUP(2,1/(ISNUMBER(SEARCH("-"&$A$8:$A$18&"-",E8))),$B$8:$B$18)' suggested by another user, specifically, if '-search' is an additional formula within it? Finally, how would I adjust the formula if the data I need to reference is on a different worksheet?
 
My current formula is:
VLOOKUP(E8,'C:/Users/jesse/Desktop/2020 Monthly Sales Info.xlsx'!Table3[#数据],2,FALSE)

You are given spreadsheet file(s) at:
- /task/files/1_58994_input.xlsx
- /task/files/2_58994_input.xlsx
- /task/files/3_58994_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_58994_output.xlsx
- /task/files/2_58994_output.xlsx
- /task/files/3_58994_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: 'Sheet1'!F8
