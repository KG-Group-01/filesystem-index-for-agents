rm(list = ls())
##第一题
library(Matrix)
(A=Matrix(c(1,4,2,2,2,3,3,1,0),nrow = 3,ncol = 3))
(B=t(A))
(C=solve(A))
A%*%B
##第二题
#(a)
setwd("C:\\Users\\oreo\\Documents\\大三上\\r语言\\课堂\\")
TV=read.csv("电视剧播量1.csv")
head(TV)
summary(TV)
#(b)
TV_new=subset(TV,剧名!="null")
#修改
TV_new=TV[!is.na(TV$剧名),]
TV_new=TV[which(!is.na(TV$剧名)),]#输出位置

#(c)
TV_score=TV_new$得分
TV_score=as.numeric(TV_score)
TV_score1=subset(TV_score,TV_score>=0&TV_score<=10)
mean(TV_score1)
#修改
mean(TV_score,na.rm=T)
##第三题
#(a)
YX=read.csv("安卓手机游戏.csv")
head(YX)
summary(YX)
#(b)
YX$热度=gsub("℃"," ",YX[,5])
YX$热度=as.numeric(YX$热度)
library(dplyr)
YX_hot=ddply(YX,.(类别),function(x){mean(x$热度)})
YX_hot[which(YX_hot==max(YX_hot$V1))-nrow(YX_hot),]
#修改
YX$热度=substr(YX$热度,1,2)#选取前两个字符
YX_hot[which.max(YX_hot$V1),]$类别#用which.max找位置
##(c)
YX_pf=YX[,2:3]
YX_pf=na.omit(YX_pf)
YX_pf$评分=as.numeric(YX_pf$评分)
mean_score=ddply(YX_pf,.(类别),function(x){mean(x$评分)})
max_score=ddply(YX_pf,.(类别),function(x){max(x$评分)})
min_score=ddply(YX_pf,.(类别),function(x){min(x$评分)})
sd_score=ddply(YX_pf,.(类别),function(x){sd(x$评分)})
score=cbind(mean_score,max_score[,2],min_score[,2],sd_score[,2])
library(reshape)
rename(score,c("V1"="mean_score","max_score[, 2]"="max_score","min_score[, 2]"="min_score","sd_score[, 2]"="sd_score"))
#修改
mean_score=ddply(YX_pf,.(类别),function(x){mean(x$评分,na.rm=T)})#提取正常数据
