##该部分使用数据为地区CO2总排放量和地区总产值
rm(list = ls())
setwd("C:\\Users\\oreo\\Documents\\大三上\\r语言\\小组作业\\")##设置路径
library(readxl)##调用readxl包
pf=read_xlsx("（5）数据.xlsx")##读入数据
pfqd=pf[,3]/pf[,2]##算出CO2排放强度=CO2总排放量/地区总产值
library(reshape)##调用reshape包
pfqd=rename(pfqd,c("碳排放量（万吨）"="排放强度"))##将向量pfqd中的变量名改为“排放强度”
pfqd=data.frame(pf[,1],pfqd)##对“地区”和“排放强度”建立数据框
px=pfqd[order(pfqd$排放强度),]##对排放强度进行排序,得出29个省份的排放强度由小到大的排名
(lg_pf=log(pf$`碳排放量（万吨）`))##将排放量取对数
(lg_pfqd=log(pfqd$排放强度))##将排放强度取对数
lg=data.frame(pf$地区,lg_pf,lg_pfqd)##对对数排放量和对数排放强度建立数据框
library(ggplot2)##调用ggplot2
p=ggplot(lg,aes(x=lg_pf,y=lg_pfqd))+##指定自变量和因变量为lg_pf和lg_pfqd
geom_smooth(method="lm",se=F,color="black",formula=y~x)+##图像属性
geom_text(aes(label = pf.地区),hjust = - 0.5,size=5)+##设置标签
geom_point()##画出lg_pf和lg_pfqd之间的散点图和回归直线
p##输出图像