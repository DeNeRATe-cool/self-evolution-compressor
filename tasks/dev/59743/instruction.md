I need to modify the formula in column G of my Excel spreadsheet so that it calculates the difference between F and J if M is blank, and switches to calculating the difference between F and M when a value is entered in M. Additionally, if both J and M are blank, I would like G to display the value of F instead of showing a #VALUE! error. In my current scenario, even when J appears to be blank because it contains a formula that returns an empty string, the error occurs. I've attached my spreadsheet for reference. If i have no cost in J or M, G shows #VALUE! 
What i would like to see is the value of F if J and M are blank.My current formula is: =IF(F3>=0,F3-M3,"")

You are given spreadsheet file(s) at:
- /task/files/1_59743_input.xlsx
- /task/files/2_59743_input.xlsx
- /task/files/3_59743_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_59743_output.xlsx
- /task/files/2_59743_output.xlsx
- /task/files/3_59743_output.xlsx

Instruction type: Cell-Level Manipulation
Answer position: G3:G5
