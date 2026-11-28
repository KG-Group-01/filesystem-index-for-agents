clear,clc
A=xlsread('2018年');%读取数据
[m,n]=size(A);%获取数据的行数与列数
C=[];%设置空矩阵，存放标准化后的元素
k=log(m);
for j=1:n
    if j==1||j==25||j==26||j==27
    C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)));%标准化负向指标   
    else
    C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)));%标准化正向指标
    end
end
P=C./sum(repmat(sum(C),30,1));
for i=1:m
    for j=1:n
        if P(i,j)==0
            P(i,j)=1;
        end
    end
end
%% 熵权法的权重
E=-k*sum(P.*log(P));%求第j项指标的熵值
d=1-E;%计算信息熵的冗余度
w1=d/sum(d);%计算各项指标的权重
W1=repmat(w1,m,1);%将权重平铺为m行1列的矩阵
%% critic法的权重
sigma=std(C);%计算各指标的标准差
rho=corr(C);%计算指标间的相关系数，形成j*j型矩阵
rho1=sum(1-rho);%计算相关系数矩阵的列和
w2=(sigma.*rho1)/sum(sigma.*rho1);%计算第j个指标的权重
W2=repmat(w2,m,1);%将权重平铺为m行1列的矩阵
%% 等权法的权重
w3=1/n;
W3=repmat(w3,m,n);%将权重平铺为m行n列的矩阵
%% 三者求和的权重
W=(1/3)*(W1+W2+W3);
Score4=sum(W.*C,2);%求熵权法赋权法下，每个省份的得分，2表示对矩阵按照行求和
xlswrite('D:\score4.xlsx',Score4)%将Sore4写入excel中
