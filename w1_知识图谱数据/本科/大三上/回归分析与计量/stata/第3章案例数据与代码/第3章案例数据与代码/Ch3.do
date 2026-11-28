
* 第三章数据分析

* 94个国家健康影响因素之统计描述与基本回归分析

scatter yqsm rjgdp /*散点图*/
scatter yqsm rjjynx
scatter yqsm rjylws
scatter yqsm pm

scatter swl rjgdp /*散点图*/
graph save scatter1
scatter swl rjjynx
graph save scatter2
scatter swl rjylws
graph save scatter3
scatter swl pm
graph save scatter4
graph combine scatter1.gph scatter2.gph scatter3.gph scatter4.gph

pwcorr yqsm rjgdp rjjynx rjylws pm, sig star(0.05)/*相关系数*/
pwcorr swl rjgdp rjjynx rjylws pm, sig star(0.05)

reg yqsm rjgdp rjjynx rjylws pm /*回归分析*/
reg swl rjgdp rjjynx rjylws pm
predict yhat
predict e, r
corr e yhat rjgdp rjjynx rjylws pm

* 2009-2016年40个国家TFP估计

scatter lny lnk /*GDP与资本投入散点图*/
graph save scatter21
scatter lny lnl /*GDP与劳动投入散点图*/
graph save scatter22
graph combine scatter21.gph scatter22.gph 

pwcorr lny lnk lnl, sig star(0.05)/*相关系数*/
reg lny lnk lnl /*回归分析*/
gen TFP=y/k^0.8155255/l^0.1497042 /*计算全要素生产率*/

gen lnyl=lny-lnl
gen lnk1=lnk-lnl
reg lnyl lnk1 /*规模报酬不变假定下的回归分析*/
gen TFP1=y/k^0.8519078/l^0.1480922 /*计算规模保持不变下的全要素生产率*/

twoway (scatter TFP TFP1) (lfit TFP TFP1)
pwcorr TFP TFP1, sig /*皮尔逊相关系数*/
spearman TFP TFP1 /*斯皮尔曼相关系数*/


* 虚拟变量回归分析
gen rjgdpfd=rjgdp*fd /*人均GDP与是否为发达国家虚拟变量的乘积*/
reg swl rjgdp rjgdpfd rjjynx rjylws pm 
reg swl rjgdp rjgdpfd rjjynx rjylws pm fd


* 受约束回归
* 案例1
reg lnyl lnk1 /*规模报酬不变假定下的间接估计*/
est store method1
constraint define 1 lnk+lnl=1  /*定义第1个约束条件（规模报酬不变的假定）*/
cnsreg lny lnk lnl, constraints(1) /*受约束回归的直接估计*/
est store method2
esttab method1 method2 using result.rtf, t r2 mtitle star (* 0.1 ** 0.05 *** 0.01) replace nogap /*保存不同方法下的估计结果*/

reg lnyl lnk1 /*获取受约束回归的RSS*/
reg lnyl lnk1 lnl /*获取无约束回归的RSS*/
display (16.933063-16.1250087)/16.1250087*317 /*计算F统计值*/
display invF(1,317,0.9) /*获取10%显著性水平下的F分布的临界值*/

* 案例2
reg swl rjgdp rjjynx rjylws pm if fd==0 /*发展中国家样本的估计结果*/
reg swl rjgdp rjjynx rjylws pm if fd==1 /*发达国家样本的估计结果*/
reg swl rjgdp rjjynx rjylws pm /*全部样本国家的估计结果*/
display [19964.5836-(28.3986713+17246.3761)]/5*(94-2*5)/(28.3986713+17246.3761) /*计算F统计值*/
display invF(5,84,0.9) /*获取10%显著性水平下的F分布的临界值*/
