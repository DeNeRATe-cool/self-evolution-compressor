I need a macro to compare two Excel sheets, YEAR1 and YEAR2, using column B as the basis for comparison. For each ID in column B, if there is a difference in any of the corresponding cells in columns C, D, E, or F of the YEAR2 sheet when compared with the YEAR1 sheet, then the differing data from YEAR2 should be copied. Additionally, if there is new data in YEAR2 that isn't in YEAR1, it should be included in the results. Conversely, if there is data in the YEAR1 sheet that isn't present in the YEAR2 sheet, the output on the resulting 'final output' sheet for those IDs should show '@is not updating' in column G. Moreover, the 'final output' sheet should be dynamically updated whenever any changes are made to the data in YEAR1 or YEAR2 sheets.

You are given spreadsheet file(s) at:
- /task/files/1_164-22_input.xlsx
- /task/files/2_164-22_input.xlsx
- /task/files/3_164-22_input.xlsx

Please manipulate the spreadsheet(s) according to the instruction above.
You must save your output to:
- /task/files/1_164-22_output.xlsx
- /task/files/2_164-22_output.xlsx
- /task/files/3_164-22_output.xlsx

Instruction type: Sheet-Level Manipulation
Answer position: 'YEAR1!'A1:G1478,'YEAR2!'A1:G1480'
