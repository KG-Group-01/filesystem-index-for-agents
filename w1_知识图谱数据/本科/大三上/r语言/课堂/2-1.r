"hello world"
####电影数据##
rm(list=ls())
setwd("C:\\Users\\oreo\\Documents\\大三上\\r语言\\")
movie=read.csv("电影数据1.csv",header = T,fileEncoding = "UTF-8")
head(movie)
exp(1000)
####判断语句
movie$type[movie$name=="美人鱼"]=="喜剧"
movie$name[movie$type=="喜剧"&movie$doubanscore>7]
##逻辑语句加减
(1!=2)+(3>4)
####输出向量
rr=c("男","女")
####判断类型
class(rr)
gender=factor(rr)
class(gender)
