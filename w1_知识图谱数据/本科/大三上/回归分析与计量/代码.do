#描述性统计和主成分分析均使用spss运行
regress lnco2 gf ed is ec mi fd hce #回归
pwcorr lnco2 gf ed is ec mi fd hce #简单相关系数检验
sw reg lnco2 gf ed is ec mi fd hce,pe(0.05) pr(0.1) #逐步回归消除多重共线性
regress lnco2 gf hce mi #重新回归
reg lnco2 gf HCE MI#回归
estat imtest,white#怀特检验
tsset year#定义时间变量
predict e1,residual
twoway scatter e1 L.e1||lfit e1 L.e1#绘制随机误差以及一阶滞后项图
estat dwatson#DW检验
estat bgodfrey#BG检验