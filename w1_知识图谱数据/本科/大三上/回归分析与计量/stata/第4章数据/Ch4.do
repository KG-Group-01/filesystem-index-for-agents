
* 第四章数据分析

* 94个国家健康影响因素之多重共线性分析

reg swl rjgdp rjjynx rjylws pm /*回归分析*/
pwcorr swl rjgdp rjjynx rjylws pm, sig star(0.1)/*得到相关系数矩阵*/
qui reg swl rjgdp rjjynx rjylws pm /*进行不展示结果的回归分析*/
estat vif /*计算VIF值*/

reg rjylws rjgdp rjjynx pm /*以人均医疗卫生支出为因变量进行回归分析*/
display 1/(1-0.9093)/*手动计算VIF值*/

sw reg swl rjylws rjgdp rjjynx pm, pe(0.05) /*进行向前引入法的逐步回归分析,0.05为变量进入与否设定的P值*/
reg swl rjgdp rjjynx pm /*人均GDP不能再引入*/
reg swl rjylws rjjynx pm /*人均医疗支出不能再引入*/

sw reg swl rjylws rjgdp rjjynx pm, pr(0.05) /*进行向后筛除法的逐步回归分析,0.05为变量筛除与否设定的P值**/
reg swl rjylws rjgdp rjjynx pm
reg swl rjgdp rjjynx pm /*删除P值最大的人均医疗卫生支出后，进一步进行变量筛除*/

sw reg swl rjylws rjgdp rjjynx pm, pe(0.05) pr(0.1) forward/*以空模型为起点的逐步回归法*/
sw reg swl rjylws rjgdp rjjynx pm, pe(0.05) pr(0.1)/*以全模型为起点的逐步回归法*/

* 94个国家健康影响因素之异方差性分析

reg swl rjgdp rjjynx rjylws pm /*回归分析*/
predict e1, r /*估计出残差，并将其记为e1*/
gen e2=e1^2 /*生成e1的平方项*/
scatter e2 rjgdp /*绘制散点图*/
graph save scatter1 /*保存散点图*/
scatter e2 rjjynx 
graph save scatter2
scatter e2 rjylws 
graph save scatter3
scatter e2 pm 
graph save scatter4
graph combine scatter1.gph scatter2.gph scatter3.gph scatter4.gph /*将四张散点图合并*/

qui reg swl rjgdp rjjynx rjylws pm /*进行不展示结果的回归分析*/
estat hettest rjgdp rjjynx rjylws pm, iid /*进行BP检验，hettest为heteroskedasticity test的缩写, 加上iid(独立同分布)的假设不需要随机扰动项符合正态性的假设*/
reg e2 rjgdp rjjynx rjylws pm /*以e2为因变量进行回归分析*/
dis 94*0.1402 /*核对BP检验中的卡方统计值（n*R^2)*/

qui reg swl rjgdp rjjynx rjylws pm /*进行不展示结果的回归分析*/
estat imtest, white /*进行white检验，imtest为information matrix test的缩写*/
qui reg swl rjjynx /*仅考虑人均受教育年限为自变量的辅助回归*/
estat imtest, white /*进行white检验，imtest为information matrix test的缩写*/

gen lne2=ln(e2)
reg lne2 rjgdp rjjynx rjylws pm /*考虑所有自变量的辅助回归*/
reg lne2 rjjynx /*仅考虑人均受教育年限为自变量的辅助回归*/
predict lne2f /*得到lne2的拟合值*/
gen e2f=exp(lne2f) /*得到WLS所要使用权重平方的倒数*/
reg swl rjgdp rjjynx rjylws pm [aw=1/e2f] /*以1/(e2f^0.5)为权重进行WLS估计*/

reg swl rjgdp rjjynx rjylws pm, r /*进行异方差稳健标准误估计,r为robust的缩写*/

reg swl rjgdp rjjynx rjylws pm 
est store OLS
reg swl rjgdp rjjynx rjylws pm [aw=1/e2f]
est store WLS
reg swl rjgdp rjjynx rjylws pm, r
est store ROLS
esttab OLS WLS ROLS using result.rtf, se r2 mtitle star (* 0.1 ** 0.05 *** 0.01) replace nogap  // rtf前为文件名称；replace为覆盖同名文件；nogap为不空格


* 教育回报率估计之内生性性分析

* 描述统计分析与回归分析

sum /*展示基本的描述统计量*/
scatter lngz jynx /*散点图*/
scatter lngz gl
scatter lngz xdwgz
reg lngz jynx gl xdwgz nf dcs /*回归分析*/
reg lngz jynx gl xdwgz nf dcs,r /*稳健标准误回归*/
reg lngz jynx gl xdwgz nf dcs zs, r /*加入“能力”后的稳健标准误回归*/

* 2SLS估计
ivregress 2sls lngz jynx gl xdwgz nf dcs (zs= mq kscj), r /*在2sls估计中使用稳健标准误回归*/
estat overid   /*进行过度识别检验*/
ivregress 2sls lngz jynx gl xdwgz nf dcs (zs= mq kscj), r first /*在2sls估计显示第一阶段估计结果*/
qui reg lngz jynx gl xdwgz nf dcs zs /*使用OLS进行回归*/
est store ols
ivregress 2sls lngz jynx gl xdwgz nf dcs (zs= mq kscj)
est store iv
hausman iv ols, constant sigmamore /*内生性hausman检验*/
estat endogenous /*内生性DWH检验*/

reg lngz jynx gl xdwgz nf dcs,r  /*不包含能力的OLS估计*/ 
est store ols_no_iq
reg lngz jynx gl xdwgz nf dcs zs,r  /*包含能力的OLS估计*/ 
est store ols_with_iq
ivregress 2sls lngz jynx gl xdwgz nf dcs (zs= mq kscj), r /*2SLS估计*/ 
est store tsls
esttab ols_no_iq ols_with_iq tsls using result.rtf, se r2 mtitle star (* 0.1 ** 0.05 *** 0.01) replace nogap  // rtf前为文件名称；replace为覆盖同名文件；nogap为不空格



* CD生产函数之模型设定偏误的检验

* 函数形式设定是否正确检验
qui reg y k l, r /*进行不展示结果的回归分析*/
estat ovtest /*纳入自变量、yhat平方、三次方和四次方的RESET检验*/
qui reg lny lnk lnl, r /*进行不展示结果的回归分析*/
estat ovtest /*纳入自变量、yhat平方、三次方和四次方的RESET检验*/
