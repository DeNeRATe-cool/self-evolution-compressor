How do I create a formula in Excel that returns 'OK' if a number in one cell falls within a specified tolerance range indicated in two other cells, 'NG' if it falls outside this range, and leaves the cell blank if no tolerance is provided? For example, input data is entered in cell F18, and the formula should check if tolerances are provided in C18 and D18 for this feature. If tolerances exist, it should then check if the value in F18 is between the sum of C18+E18 and C18+D18. The result should be 'OK' in U18 if within tolerance, 'NG' if out of tolerance, and blank if no tolerance is set. However, if the character 'x', 'y', or 'z' appears in column B, the result should also remain blank regardless of other conditions.  
My current formula is:    IF(OR(F3="OK",AND(F3<=$E3+C3,F3>=$D3+C3,F3<>"")),"OK",IF(F3="","",IF(E3="","","NG")))

You are given spreadsheet file(s) at:
- /task/files/1_55399_input.xlsx
- /task/files/2_55399_input.xlsx
- /task/files/3_55399_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_55399_output.xlsx
- /task/files/2_55399_output.xlsx
- /task/files/3_55399_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: U3:U35
