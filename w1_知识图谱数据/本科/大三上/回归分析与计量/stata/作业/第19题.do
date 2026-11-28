gen lnYL=lnY-lnL
gen lnKL=lnK-lnL
reg lnYL lnKL
est store method1
constraint define 1 lnK+lnL=1
cnsreg lnY lnK lnL,constraints(1)
est store method2
esttab method1 method2 using result.rtf,t r2 mtitle star(* 0.1 ** 0.05 *** 0.01) replace nogap
reg lnYL lnKL
reg lnYL lnKL lnL
display (5.08861356-5.07030286)/5.07030286*28
display invF(1,28,0.9)
