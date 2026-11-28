* chane working dictory 
cd ""

save data_raw, replace 

*** load stata file 
clear all 
use data_raw, clear 

* remove percentage of the data 
* generate new variables 
gen r_m1 = m1/100

* replace existing variable 
replace m1 = m1/100
 
* loop to remoe percentage 

foreach x of varlist m3 m6 yr*{
replace `x' = `x'/100
}

***********************************
* pca
pca m* yr*

factor m* yr*

****************************************
* regression analysis 

* 构建因子
* egen 构建描述性统计变量,mean, std, max, min
egen level = rowmean(m* yr*) 
gen slope = yr10 - m3
gen curve = 2*yr5 - m1 - yr10

reg m1 level slope curve 

*clear existing regression stored resutls 
eststo clear 

foreach y of varlist m* yr*{
eststo `y': reg `y' level slope curve 
* output to word 
outreg2 using reg1.doc, append bdec(3) se ctitle(`y') addtext(Prov FE, YES, Time FE, YES)

}

* output resutls 
esttab * , star(* 0.1 ** 0.05 *** 0.01) stats(N r2)
help esttab 

* output to excel 
xml_tab *, below tstat stats(N r2 r2_a) stars(0.01 0.05 0.1) save(reg.xml)












