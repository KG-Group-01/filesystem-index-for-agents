setwd("C:\\Users\\oreo\\Documents\\大三下\\时间序列分析\\")

#5.5
data = read.csv('习题5.5数据.csv',header = F)
colnames(data)=c("Year","Corn prices","Corn supply","Farm wages","Hog prices","Hog supply")
x1=ts(data$`Corn prices`,start = 1867)
x2=ts(data$`Corn supply`,start = 1867)
x3=ts(data$`Farm wages`,start = 1867)
x4=ts(data$`Hog prices`,start = 1867)
x5=ts(data$`Hog supply`,start = 1867)

plot(x1)
plot(diff(x1))
for(i in 1:6) print(Box.test(diff(x1),i))
acf(diff(x1))
pacf(diff(x1))
#对玉米价格序列拟合疏系数模型 ARIMA (0.1,(7))，参数估计值如下
fit1=arima(x1,order=c(0,1,7),transform.pars = F,fixed = c(0,0,0,0,0,0,NA))
fit1
library(forecast)
fore1=forecast(fit1,h=10);fore1#对玉米价格序列进行10期预测，预测值如下：
plot((fore1))#预测效果图

plot(x2)
plot(diff(x2))
for(i in 1:6) print(Box.test(diff(x2),i))
acf(diff(x2))
pacf(diff(x2))
#对玉米产量拟合arima（0，1，1）模型
fit2=arima(x2,order=c(0,1,1));fit2
library(forecast)
fore2=forecast(fit2,h=10);fore2
plot((fore2))#预测效果图

plot(x3)
plot(diff(x3))
for(i in 1:6) print(Box.test(diff(x3),i))
acf(diff(x3))
pacf(diff(x3))
#对工人工资序列拟合疏系数模型 ARIMA ((1,13),1,0)，参数估计值如下
fit3=arima(x3,order=c(13,1,0),transform.pars = F,fixed = c(NA,0,0,0,0,0,0,0,0,0,0,0,NA))
fit3
library(forecast)
fore3=forecast(fit3,h=10);fore3
plot((fore3))#预测效果图

plot(x4)
plot(diff(x4))
for(i in 1:6) print(Box.test(diff(x4),i))
acf(diff(x4))
pacf(diff(x4))
#对生猪价格拟合arima（3，1，0）模型
fit4=arima(x4,order=c(3,1,0));fit4
library(forecast)
fore4=forecast(fit4,h=10);fore4
plot((fore4))#预测效果图

plot(x5)
plot(diff(x5))
for(i in 1:6) print(Box.test(diff(x5),i))
acf(diff(x5))
pacf(diff(x5))
#对生猪产量拟合疏系数模型arima（（2，3，5），1，0）
fit5=arima(x5,order=c(5,1,0),transform.pars = F,fixed = c(0,NA,NA,0,NA))
fit5
library(forecast)
fore5=forecast(fit5,h=10);fore5
plot((fore5))#预测效果图


#6.2
data = read.csv('习题6.2数据.csv',header = F)
x=ts(data$V2,frequency = 12)
plot(x)
fit1=decompose(x)#因素分解法
fit1$trend#提取该序列的趋势效应
plot(fit1$trend)
fit1$figure#取该序列的季节效应
plot(1:12,fit1$figure,type="o",xlab="Month")
fit2=HoltWinters(x)#使用HoltWinters加法模型拟合该序列的发展
fit2
library(forecast)
fore=forecast(fit2,h=24)
plot(fore)
lines(fore$fitted,col=2)
acf(diff(x))
pacf(diff(x))
#用arima季节模型拟合
fit3=arima(x,order = c(1,1,0),seasonal = list(order=c(0,1,1),period=12))
fit3
plot(x)
lines(fitted(fit3),col=2)

c(mean(na.exclude(fit1$random)^2),mean(x-fit2$fit[,1]^2),mean(fit3$residuals^2))
#因素分解和HoltWinters三参数指数平滑无法计算AIC,BIC的值，单纯考虑方差是因素分解方法拟合的模型方差最小


#6.8
data = read.csv('习题6.8数据.csv',header = F)
x=ts(data$V1,frequency = 12)
plot(x)
#该序列时序图具有季节效应，趋势效应和随机波动
fit1=decompose(x)#因素分解法
plot(fit1)
fit2=HoltWinters(x);fit2# 使用Holt - Winters 模型对该序列进行预测
plot(fit2)
library(forecast)
fore1=forecast::forecast(fit2,h=20)
plot(fore1)
lines(fore1$fitted,col=2)
#或使用arima模型预测
library(aTSA)
adf.test(diff(diff(x,12)))
fit3=arima(x,order=c(2,1,0),seasonal = list(order=c(0,1,1),period=12))
fit3
fore2=forecast::forecast(fit3,h=60)
plot(fore2)
lines(fore2$fitted,col=2)
