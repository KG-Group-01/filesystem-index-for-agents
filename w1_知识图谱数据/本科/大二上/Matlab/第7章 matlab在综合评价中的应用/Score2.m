clear,clc
A=xlsread('2019年');%读取数据
[m,n]=size(A);%获取数据的行数与列数
C=[];%设置空矩阵，存放标准化后的元素
for j=1:n
    if j==1||j==25||j==26||j==27
    C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)));%标准化负向指标   
    else
    C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)));%标准化正向指标
    end
end
sigma=std(C);%计算各指标的标准差
rho=corr(C);%计算指标间的相关系数，形成j*j型矩阵
rho1=sum(1-rho);%计算相关系数矩阵的列和
w=(sigma.*rho1)/sum(sigma.*rho1);%计算第j个指标的权重
W=repmat(w,30,1);%将权重平铺为30行1列的矩阵
Score2=sum(W.*C,2);%求critic法赋权法下，每个省份的得分
xlswrite('D:\score2.xlsx',Score2)%将Sore2写入excel中
