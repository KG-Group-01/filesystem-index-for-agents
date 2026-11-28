rm(list=ls())
setwd("C:/Users/oreo/Documents/大三下/数据挖掘/数据挖掘作业3")
da=read.table("abalone.data",sep=',',header=F)
abalone=cbind(da[,c(1:8)],da[,9]+1.5)
sum(is.na(abalone))#因此没有缺失值
colnames(abalone) = c("Sex", "Length", "Diameter", "Height", "Whole_weight", "Shucked_weight", "Viscera_weight", "Shell_weight", "Age")
#拆分数据集(抽样)
set.seed(5)
index=sample(nrow(abalone),2000)
#(一）经典线性回归
lm.fit=lm(Age~.,data=abalone,subset=index)
summary(lm.fit)
mse_1=mean((Age-predict(lm.fit,abalone))[-index]^2)
mse_1

#最优子集回归
library(leaps)
regfit=regsubsets(Age~.,data=abalone,subset=index,nvmax=9)
regfit.s=summary(regfit)
regfit.s
coef_7=coef(regfit,7)
pre_2=model.matrix(Age~.,abalone)
pred=pre_2[,names(coef_7)]%*%coef_7
mse_2=mean((Age-pred)[-index]^2)
mse_2
#Ridge回归
x=model.matrix(Age~.,abalone)[,-1]
y=abalone$Age
library(glmnet)
set.seed(1)
cv.out1=cv.glmnet(x[index,],y[index],alpha=0)
bestlam.ridge=cv.out1$lambda.min
bestlam.ridge
result.ridge=glmnet(x[index,],y[index],alpha=0,lambda=bestlam.ridge)
pred.ridge=predict(result.ridge,s=bestlam.ridge,newx=x[-index,])
mse3=mean((y[-index]-pred.ridge)^2)
mse3

#lasso回归
set.seed(1)
cv.out2=cv.glmnet(x[index,],y[index],alpha=1)
bestlam.lasso=cv.out2$lambda.min
bestlam.lasso
result.lasso=glmnet(x[index,],y[index],alpha=1,lambda=bestlam.lasso)
pred.lasso=predict(result.lasso,s=bestlam.lasso,newx=x[-index,])
mse4=mean((y[-index]-pred.lasso)^2)
mse4

#主成分分析
library(pls)
set.seed(2)
pcr.fit=pcr(Age~.,data=abalone,subset=index,scale=TRUE,validation="CV")
summary(pcr.fit)
validationplot(pcr.fit,val.type = "MSEP")
pred.pcr=predict(pcr.fit,x[-index,],ncomp=4)
mse5=mean((y[-index]-pred.pcr)^2)
mse5

#Cubic Spline回归
library(splines)
abalone_2=data.frame(x,y)
spline.fit=lm(y~ns(SexI,df=6)+ns(SexM,df=6)+ns(Length,df=6)+ns(Diameter,df=6)+ns(Height,df=6)+ns(Whole_weight,df=6)+ns(Shucked_weight,df=6)+ns(Viscera_weight,df=6)+ns(Shell_weight,df=6),data=abalone_2[index,])
pred.splines=predict(spline.fit,newdata=abalone_2[-index,])
mse6=mean((y[-index]-pred.splines)^2)
mse6
#局部回归
library(splines)
local.fit=loess(y~Length+Diameter+Height,data=abalone_2[index,], span = 0.75)
pred.local=predict(local.fit,newdata=abalone_2[-index,])
mse7=mean(na.omit((y[-index]-pred.local)^2))
mse7
