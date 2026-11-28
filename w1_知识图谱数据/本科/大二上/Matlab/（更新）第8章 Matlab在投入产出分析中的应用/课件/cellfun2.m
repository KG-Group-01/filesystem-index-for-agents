clear,clc
C = {[1,2,3;4,5,6;7,8,9], [2 5 1;4,6 3;3,4,5]};
M1=cellfun(@sum,C,'UniformOutput',false);%以元胞数组的形式返回M1
M2=cellfun(@sum,M1)%以数值形式返回M2,M2为元胞数组每一个子元胞的和
%两句话可以合并写成如下形式：
M3=cellfun(@sum,cellfun(@sum,C,'UniformOutput',false))

